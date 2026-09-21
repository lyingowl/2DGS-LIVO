# T-S6-6：FAST-LIVO2 同机竞争的隔离对照（设计冻结）

**前置**：`plan.md` §12.2（阶段 6 已关闭为负结果）、§12.3（T-S6-5 诊断）、`review.md` §AZ。
**性质**：与 T-S6-5 同级——**纯诊断性**。不重新判定 H6、不重开阶段 6 验收、不解锁阶段 7、
不设通过/失败阈值、不写入 `docs/paper_evidence.md`。
**状态**：本文件在**任何测量之前**冻结（§0 纪律：先冻结口径、再采数据）。

---

## 1. 要闭合的具体缺口

`plan.md` §12.2 的原话（同一句在「已确立」段与 H6 判定段各出现一次）：

> 失败与观测到的系统行为（主循环 `iter_ms` 60–70 ms 计算受限、FAST-LIVO2 同机、
> `pointcloud_queue_full`/`low_motion_drop`/`pointcloud_extend` 等负载现象）共现，但
> **未通过隔离对照确定各因素占比**（缺"无 FAST-LIVO2 同机"基线、缺 GPU 利用率采样）

`review.md` §AZ 进一步判定：

> "FAST-LIVO2 竞争已归因""协议已完全清白"表述过强，尚无隔离对照支撑

因此本任务只做两件被点名的事：**(a) 建立"无 FAST-LIVO2 同机"基线；(b) 补 GPU 利用率采样。**
不重跑 run001/run002 的四门槛判定，不产出新的验收结论。

## 2. 为什么不用 `--offline_replay_dir` 作基线

仓库里已有一条离线 replay 通路（`t5_run_baseline.py` → `train_slam.py --offline_replay_dir`）。
**它不适合作为本任务的基线**，理由是可验证的代码事实：

- `train_slam.py:2120`：`ordered=not bool(offline_replay_dir)`。
  走离线 replay 会**翻转 `DynamicVoxelMap` 的有序语义**——关闭 trimmed/out-of-order 拒绝与
  过期 cell 清理（见 `CLAUDE.md`「DynamicVoxelMap ordered/unordered mode」）。
  在线闭环的门槛②正是在这套有序语义下测得的，翻掉它就不是单因素对照。
- 离线 replay 不发布 `/slam_2dgs/*`，在线发布链路（门槛③）完全不在场。
- 离线 replay 的输入窗口与在线 run 的窗口没有对应关系。

## 3. 采用的基线：派生话题录制/回放

`ros_bridge.py:21–23` 读取的三个输入话题**都是普通 ROS 话题参数**：

```python
self.image_topic = rospy.get_param('~image_topic', '/rgb_img')
self.odom_topic  = rospy.get_param('~odom_topic',  '/aft_mapped_to_init')
self.cloud_topic = rospy.get_param('~cloud_topic', '/cloud_registered')
```

它们是 FAST-LIVO2 的产物，`Dynamic01.bag` 里**没有**（已核实），但一旦录下来就是普通 bag。
于是：**把这三个话题录一次，然后在 FAST-LIVO2 停止的情况下回放**，得到的是

- 同一批消息、同一内容、同一时间戳；
- 走**逐字节相同**的 `ros_bridge` 消费路径与 commit 代码；
- `ordered=True` 保持（未走 `offline_replay_dir` 分支）；
- 在线发布链路（`/slam_2dgs/*`、`/dynamic_voxel_*`）全部在场。

即一个干净的"无 FAST-LIVO2 同机"对照。

## 4. 三臂设计（关键改进）

朴素的"在线 vs 回放"两臂对照有一个隐含混淆：**同时改变了"是否有同机租户"和"输入从哪来"**。
拆成三臂即可把两个因素分开：

| 臂 | FAST-LIVO2 | GS 输入 | 用途 |
|---|---|---|---|
| **w1** | 启动 | `Dynamic01.bag` 实时（`--clock`） | 复现 run001/002/diag001 的条件 |
| **w2** | **停止** | 派生 bag 回放 | **"无 FAST-LIVO2 同机"基线** |
| **w3** | 启动 | 派生 bag 回放 | 同机租户在场，但输入固定 |

由此得到三个可分辨的差值：

- **w3 − w2 = 同机租户的净效应**（输入固定）。这是 §12.2 点名缺失的那个量。
- **w1 − w3 = 输入通路（实时 vs 回放）的效应**（同机租户固定）。
- **w1 − w2 = 总效应**。

**w1 与 w3 之间的唯一差别是 GS 的输入来源**；**w2 与 w3 之间的唯一差别是 FAST-LIVO2 在不在**。
两两之差因此各自单因素。

### 4.1 派生 bag 在 w1 期间录制

w2/w3 回放的派生 bag **在 w1 的同一窗口内录制**，从而 w2/w3 消费的消息流与 w1 消费的
**逐条相同**（同时间戳、同内容）。不另起一次录制，避免引入第二次运行的场景差异。

### 4.2 已知的不等同因素（必须登记，不假装对照是完美的）

1. **bootstrap 帧不同**。w1 的首个点云是 FAST-LIVO2 在训练节点就绪时已产出的那帧；
   w2/w3 的首个点云是派生 bag 的第一条消息。地图初始化因此不完全相同。
   稳态窗口（T1 之后、已过 10 s 稳定期）的统计由每迭代成本主导，故预期影响有限，但登记为残余差异。
2. **TF 链路**。w2 无 FAST-LIVO2，`camera_init → aft_mapped` 的前半段不在场。
   本任务不判门槛③，故不影响结论；但 `tf_check.txt` 在 w2 的缺失**不构成数据不足**。
3. **`rosbag record` 的 I/O**。为保持对称，三臂都录同样的三个话题（w1 录实时、w2/w3 录回放）。
   写入速率约 9.8 MB/s，三臂一致。
4. **逐进程 GPU 利用率不可得**。本机（RTX 3060 Laptop GPU）实测：
   `nvidia-smi --query-accounted-apps=pid,gpu_util,mem_util` **只返回表头、无数据行**
   （accounting 模式未启用），而 `--query-compute-apps=pid,used_memory` **可用**。
   因此归因只能靠 **全局 `utilization.gpu`/`utilization.memory` + 逐进程显存 + 时间分臂**，
   不能做逐进程 GPU 周期归因。此项登记为**方法局限**，不得淡化。

## 5. GPU 利用率采样（缺口 (b)）

`scripts/s6_run_online.py` 现有采样器只有显存：

```python
monitors['gpu'] = start(
    f'timeout {int(measure_sec + 30)} nvidia-smi --query-gpu=timestamp,memory.used '
    f'--format=csv -l 1', raw_dir / 'gpu_mem.csv')
```

**改动**：新增一个并行采样器写 `gpu_util.csv`，
查询 `timestamp,utilization.gpu,utilization.memory,memory.used`，采样间隔 1 s。

- **保留 `gpu_mem.csv` 原样不动**，因为 `scripts/s6_analyze_runs.py:92 gpu_peak()` 读它，
  且 run001/002/diag001 的历史产物是同格式，改格式会破坏跨 run 可比性。
- 新增 `gpu_util.csv` 是纯增量文件，不改既有解析。

**采样不能追溯归因 run001/002**：那两个 run 没有利用率数据，事后补采样是不可能的。
本采样只能刻画**本次新采集的三个对照臂**。这一点必须写在结论里，防止被读成"run001/002 的竞争已被证明"。

## 6. 窗口与口径（沿用已接受的先例，不新造阈值）

- 时钟模式 `sim`（`/use_sim_time=true` + `rosbag play --clock`），与 §12 要求及 run001/002 一致。
- T0 = 训练节点打印 `Data flowing. Starting training loop.`；T1 = T0 + 稳定期；分析窗 = `[T1, T1+60s]`。
  与 T-S6-5 相同，**不回看挑选窗口**。
- 主指标：`fps_log.csv` 的 `fps` 中位数与 p10（复用 `scripts/s6_analyze_runs.py` 的窗口逻辑，该脚本 run-agnostic）。
- 辅助：`iter_ms_mean`、`data_wait_ms_mean`、`[TIMING]` 分段（三臂均开 `--verbose_slam_logs`，
  这样每臂都能给出 render/optstep/backward 的分解，而不只是总 FPS）。
- 三臂 **measure=120 s、stabilize=10 s**，与 run001/002/diag001 同口径。
- 每臂跑 **1 次**（诊断定位，非可重复性验收）。若同一臂内部 `fps` 波动明显（>10%），
  在报告中登记为噪声，不掩盖。

## 7. 判定纪律

- **不设通过/失败阈值**，只报告三臂的 FPS 中位数/p10 与分段分解，以及臂间差值。
- 若 w3 − w2 ≈ 0，则**同机租户对主循环吞吐的净效应在当前分辨率下未观察到** ——
  这是一条与"竞争已归因"相反的、同样有价值的结论，必须如实报告。
- 若 w3 − w2 显著为负，则给出量级，但**不**外推为"优化掉 FAST-LIVO2 即可达 30 FPS"——
  那需要 w2 的绝对水平本身接近 30 FPS 才成立，报告中必须同时给出该前提是否满足。
- 不重跑四门槛、不改 §12.2 裁定、不解锁阶段 7、不写入 `docs/paper_evidence.md`。

## 8. 产物

- `docs/stage6/s6_iso_w1_raw_results/`、`s6_iso_w2_raw_results/`、`s6_iso_w3_raw_results/`
  （沿用 `s6_run_online.py` 既有产物集，新增 `gpu_util.csv`）。
- 派生 bag：`output/s6_iso/derived_<run_id>.bag`（`output/` 已被 `.gitignore` 忽略，
  约 1.5 GB/150 s，不入 git）。
- 报告：`docs/stage6/s6_isolation_diagnosis.md`。

## 9. 执行方式

沿用 review §AX 已接受的先例：由 agent 按用户指令用脚本执行，无需人工多终端操作。
