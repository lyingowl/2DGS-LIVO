# KF-E 时钟最终定点复核

日期：2026-10-22  
范围：仅检查 B1 新增接点、`clock_fix_increment.patch`、最新报告中的 `alt_elapsed_sec` 与 run-control/clock preflight。  
未启动 GPU/ROS；未重跑 B2/B3、参考资产或位姿全量；未修改源码/plan/旧证据。

## 裁决

**gpu_ready = true。B1 的时钟阻断已关闭；当前没有剩余功能性启动阻断。**

- 启动器：`rosgraph.Master('/kf_e_master_probe', uri)` 显式绑定本次 task URI；同一
  master 完成 `setParam/getParam('/use_sim_time', False)`。
- 训练：ready 前执行 `_verify_recv_clock_contract`，要求 `/use_sim_time` 显式 false、
  `rospy.Time.now()` 与 wall 差 ≤1 s、`recv_age/chosen_age ∈ [0,4 s]` 且
  `chosen≈recv`；失败不写 ready、不绑预算。
- 新增 CPU 反例：clock preflight **8/8**，run-control **8/8**。
- `terminal_eval` 已把替代位姿耗时单独写入
  `alternatives.elapsed_sec`（局部变量 `alt_elapsed_sec`）；主 40 的
  `eval_elapsed_sec` 不被替代批次混入。

## B1 定点核对

`scripts/tm_kf_e_runner.py:411-465`：

- task-local `roscore` 使用随机空闲端口；`env['ROS_MASTER_URI']=uri` 只用于 roscore；
- 在创建 `rosgraph.Master` 前设置 `os.environ['ROS_MASTER_URI']=uri`，并显式传
  `rosgraph.Master('/kf_e_master_probe', uri)`；
- `_pin_master_param(uri, master)` 用同一对象 `setParam/getParam`，拒绝非 false/0；
- 任一 publisher/train node init 之前完成 pin；后续 `ros_master.json` 记录
  `use_sim_time=false`、`pinned_before_node_init=true`；
- `finally master.stop()` 覆盖正常与失败路径。

`train_slam.py:2631-2680, 3296-3301`：

- 在首帧后、`r4_flow.ready`（约 3664）和 `write_ready_marker`（约 3700）之前调用；
- `param` 必须为 false/0，`now_ros` 与 `time.time()` 差 ≤1 s；
- `recv_ts`/`ts` 必须有限且 >0，`chosen` 与 `recv` 差 ≤0.25 s，
  `recv_age`/`chosen_age` 在 `[-0.5,4.0] s`；
- `header_age` 只记录，不参与 wall 比较；LiDAR 0.1 s、优化 139.869257 s 未改；
- 失败抛 `RuntimeError`，不写 ready、不开始训练；证据写
  `<model>/clock_preflight.json`。

`test_tm_kf_e_clock_preflight.py` 8/8：显式 task URI、非 false 拒绝、正常
wall/recv/chosen、sim=true 拒绝、非 wall Now 拒绝、stale recv 拒绝、空相机拒绝。
`test_tm_kf_e_run_control.py` 8/8：独立 attempt、第二臂失败停止、fixed-40 无效停止、
terminal 无效停止、`not_started`、`--execute` 必填、master pin 记录。

## alt_elapsed_sec

`utils/terminal_eval.py:430-505`：

- `alt_started = monotonic_ns()` 包住替代 `build_cameras` + `probe.batch`；
- `alt_elapsed_sec = (monotonic_ns() - alt_started) / 1e9`；
- 写入结果 `alternatives.elapsed_sec`，独立于主 40 的 `eval_elapsed_sec`；
- 主 40 digest/epoch/n_gaussians 与主分母不变。

最新 `test_terminal_eval.json` 已含 `alternatives.elapsed_sec`（约
`3.066e-06 s`）。该字段名为嵌套的 `elapsed_sec`，不是顶层 `alt_elapsed_sec`；语义上
已单独列出替代位姿耗时。无需为命名再加启动门。

## 两 seed 敏感性执行方式

`tm_kf_e_pose_sensitivity.py` 仍按单 seed 计算；实跑后分别运行 seed0/seed1，由独立
复核在实验报告中显式做 OR：任一 `pose_sensitive=true` 即拒绝采纳。按用户确认，这
是执行方案，不再要求自动 wrapper 作为启动门；主 40、主位姿和alt渲染逻辑不变。

## 当前执行入口

```bash
/home/zcyf/anaconda3/envs/gs_env/bin/python \
  scripts/tm_kf_e_runner.py run \
  --package output/s6/tmr_preflight/kf_e_execution_prepare --execute
```

串行 `ctl_s0→cand_s0→ctl_s1→cand_s1`，每臂 `ready+139.869257 s`，四臂优化合计
`559.477028 s`；发布宽限 ≤10 s；任一手臂失败停止后臂、保留 attempt。按既有条件
授权，本次只允许这一轮既定四臂预算，不补跑、不放宽阈值。

## 当前关键 hash

| 项 | SHA256 |
|---|---|
| `task_increment.patch` | `bf516c078bd15c1229c83c4826e96b240ece4151e91056ad8ed3e014e38ac2b0` |
| `clock_fix_increment.patch` | `27011edba31a86a4ba5f4f869ac726954729f35a5ac47e9db189d4ef2813b646` |
| `scripts/tm_kf_e_runner.py` | `e43a2071baa95993553a4aeefbf5334944f1ac5e5010c8104c71273274321320` |
| `train_slam.py` | `691cb02d4bb130880958f8bb284fd369f4ffc56926e6f8375ae2b4a4245b0ead` |
| `utils/terminal_eval.py` | `a6d91d714d71e8293cd91a035fc1cf6c8cfbe36c0382c249314c7a8932958f7a` |
| `scripts/test_tm_kf_e_clock_preflight.py` | `187a17c1858840f21540f572e6a3aa7ba76d77f8be36bbc8847bc4e0294038c9` |
| `scripts/test_tm_kf_e_run_control.py` | `08cd9ed4de1f15af7e9bdb07fc11bab24d14a6dc99c6c1dd56f4d1c1c0062029` |

`clock_fix_increment.patch.sha256`、`delivery.md` 与 `manifest.json` 当前均指向
`27011e…`；总 patch 与 `task_increment.patch.sha256` 指向 `bf516c…`。若 Coder 最终
重写 hash 文件，以源码/补丁实际字节复核为准，不改本裁决的接点判断。

## 非阻断备注

- 报告 §9 仍保留“B1 等待 Reviewer 追加补正后冻结”的旧措辞；B1 实现与 CPU 证据已
  完成，属文档滞后。
- `alt_elapsed_sec` 以 `alternatives.elapsed_sec` 落盘；若下游要求顶层同名键，可在
  报告读取端映射，不影响启动或采纳。
- 本次未启动 GPU/ROS，未修改源码/plan/旧证据；B2/B3 与参考资产沿用已通过结论，不重审。
- 最小核验 JSON：`output/s6/tmr_preflight/kf_e_execution_prepare/revision3_clock_review/minimal_checks.json`
  （`gpu_ready=true`，clock/run-control 8/8，alt elapsed，入口与 hash）。

**结论：B1 关闭，gpu_ready=true；可按上述入口执行一次既定四臂预算。**
