# KF-STOP-3 单臂实跑报告

日期：2026-10-22。运行范围：R2 Reviewer 已判 `prepare_ready=true` 后，按授权仅执行一次 `ctl_s0`。未 prepare、未改源码/冻结输入、未重试或补臂；本报告只分析该 attempt，不改其原始账本。

## 1. 命令、基线与attempt

执行命令（与冻结命令一致）：

```bash
/home/zcyf/anaconda3/envs/gs_env/bin/python scripts/tm_kf_stop_gate.py run --execute --freeze-anchor-sha e75e9927b596e51c9e4a761c79d333a549be5ba1152f22383063f90ba6b4c2d4
```

执行前快照在`output/s6/tmr_preflight/kf_stop_run/pre_run_snapshot.json`：HEAD=`630f0f9ca334084647d4ec5207d41896f2e9f18a`；dirty porcelain SHA256=`08975d2397e299a8ee9d68d82f226ca03086eb2cd0e985fd8ea6307bcfda62fa`；执行前 tracked diff SHA256=`eb5e80be34cc52f9f41b3afbf6378dffe601e8c3dc1170bcb3c52a64ff3d0e1c`（925,442 bytes）。原始状态与tracked diff副本保存在同目录。冻结bag/split/fixed40/替代/odom-full-v2索引分别由该快照记录；执行后`input.sha256`、`source.sha256`、`consumed_source.sha256`逐项复核均通过，冻结输入及9个命名源/16个consumed源未漂移。

唯一attempt：`output/s6/tmr_preflight/kf_stop_gate/attempts/attempt_20261022T143722Z/`。runner `ok=true`，`ctl_s0 train_rc=0`、publisher `rc=0`；未启动其他臂、未重试。handshake `phase=complete`，released/published均为11,718/11,718，failure=null，满足≤10s publisher grace。publisher日志记录22:39:53.499完成释放；训练日志记录22:39:51.242 ROS清理结束。

## 2. 统一截止机制结果

| 项目 | 实测 |
|---|---:|
| ready / D | `136545502999794` / `136685372256529` monotonic ns |
| 实际D偏移 | 139.869256735 s；相对139.869257 s为−265 ns |
| C / margin | `136684872256529` ns / 500,000,000 ns |
| 训练measurement stop | `136684920974294` ns，即C后48.718 ms、D前451.282 ms |
| gate排空等待 | 442.487 ms；随后CLOSED并冻结 |
| 新接纳 | C后0、D后0；拒绝0、失败0、abort 0 |
| 最终in-flight | active=0；started/completed均1,489 |
| completion跨C / 跨D | 1 / 0 |

唯一跨C的工作是`optimizer_step iter:1437`：提交发生于C前73.831 ms，真实同步完成发生于C后18.082 ms、D前481.918 ms；未越D。R4 submit时间为`136684798477073` ns，距D 573.779 ms；R4同步完成为`136684884663858` ns，距D 487.593 ms。map写入均在D前完成，R3记录`map_mutation_after_deadline=false`、`map_mutation_failed=false`；没有D后completion或terminal污染。

gate按kind的完成数：bootstrap 1（pre-bound初始化域）、pointcloud_extend 607、densify_and_prune 4、SH degree 1、voxel update 438、optimizer step 438。R3 mutation ledger共612行（bootstrap 1、extend 607、densify 4）；map-write queue depth没有观测，仍为unknown/null。stop_gate分析结果`gate_observation_valid=true`、`quality_endpoint.legal=true`。

## 3. 终点快照与固定评测

- terminal：receipt `complete`，438份receipt；终点gate valid、无overrun、无D后地图写入、无map mutation failure。terminal支持59条测量；消耗/观察水位均为138.600041866 bag-progress秒。
- 地图：bootstrap时527点；terminal为31,706 Gaussians、map epoch 1,055。`snapshot_digest=3ae934f74a151dac5c65fcbce0f7c492ced4ba4dbd82d701186dd6a8210de63d`；`map_content_digest=94d77a6910df9013130960425ff8a77fa036af13baf7ca35af740365f0b2c0d6`。
- 固定主端点：40/40，`status=valid`，与terminal的digest/epoch一致；评测耗时0.343 s（截止后，不计优化预算）。RGB/odom watermark均为138.137328609。
- 替代位姿：2/2（记录4136、8224），与主40使用同一快照digest；只作pose sensitivity诊断，不替代主位姿。

此单臂没有配对质量对照，故只判终点**协议合法**，不产生质量增益、质量采纳或AUX效果结论。

## 4. 绝对服务量与边界

submit ledger：request 1,437、lock acquire 1,437、实际submit 438、CUDA sync completion 438、cancel 999（999均为`aux_skip`）、reject 0。R4另外报告optimizer_completed事件434，integrity汇总completed_steps 419；这是不同receipt/有效完成统计口径，未合并为同一分母。optimizer完成速率3.117/s，最长零更新间隔1.745 s。

输入/Provider：RGB与odom各接收2,778，runtime pairs 2,756，runtime odom冲突0、缺失runtime对象0；pair决策accepted 418（R4为359 train+59 test）、rejected 1,367、flushed 968。R4记录cloud_received 5,574、enqueued 6,466、dequeued 4,996、sampled 1,332、cloud outcomes 1,451；桥队列最大500，queue-full drops 1,801、invalid 63、sync observation lost 7。队列满与丢弃为实测服务损失，不以stop机制通过抵销。

R4 service并未通过：`realtime_pass=false`、`measured_realtime=false`；train timely为7/338（≤1 s门，失败），transport drop为953/2,656（R4判fail）；preview 9/9 freshness通过，但preview rate/gap为insufficient，最大间隔33.432 s；资源、integrity与window结论insufficient。优化预算事件门为pass，但这不代表服务率或端到端实时通过。优化服务窗报告complete=false、elapsed 134.418 s；不能把提前停止的g=0.5 s当作吞吐收益，也不能与旧KF-OBS作因果比较。

训练日志多次报告dynamic voxel latency约60,242,6xx s并发送empty clear cloud；本次不主张产生有效动态体素发布。另观察到NumPy linalg overflow警告，未在本次执行任务中诊断。以上均保留为边界/后续证据，未触发补跑或源码修复。

## 5. 判定与交付

- **停止接纳/排空机制：本次限定验收通过。** 无C后新接纳、无D后完成、active最终为0，single terminal/fixed40合法。
- **固定40协议端点：通过合法性门。** 40/40及替代2/2共用摘要/epoch；无质量比较结论。
- **服务/实时性：未通过或证据不足。** 按R4实测drop、timeliness、queue与preview状态原样报告。
- g=0.500 s仍是冻结经验值；此单不估算未来上界、不证明吞吐收益。

独立只读分析输出：`output/s6/tmr_preflight/kf_stop_run/analysis/stop_gate.json`。执行摘要、执行前dirty快照、attempt文件hash清单与空执行patch均在`output/s6/tmr_preflight/kf_stop_run/`。无本轮源码改动，执行轮空patch为0 bytes；实现差异引用已审R2总patch `1dd20f9814799e6c6d3e9360c8079efb48bc886cd4270dd2ea096db7b850129e`。原始attempt保留，不重写；没有git commit/push。
