# SCALE-V 单次 ON 实跑报告（修复版小批量 `_scaling` 验证）

日期：2026-10-21  
范围：按 `docs/stage6/tmr_preflight/tm_scaling_diagnostic_prereg.md` 执行**一次**固定版本 ON。输入为冻结 bag `output/s6_iso/derived_w1.bag`、冻结 identity/probe、seed 0；预算仍为 `ready + 139.869257 s`。未改 plan/review/旧 run/旧报告，未启动 M3 四跑或新算法，未在运行中修改源码。  
授权：用户 2026-10-21 批准按顺序执行 plan.md §12.8.24.25 的下一步 SCALE-V 单次真实 GPU/ROS 验证。

## 1. 裁定摘要

**本次正式 ON 运行完成，退出码 0，未出现 `_scaling` 快照失败，诊断目录为空。**

关键覆盖事实：

| 项 | 实测 | 判定 |
|---|---:|---|
| 实际 N=1 小批次 | **1** 次（iteration 348） | 已覆盖 |
| 实际 N=2 小批次 | **1** 次（iteration 635） | 已覆盖 |
| 实际 N=3 小批次 | **5** 次（iteration 270/369/583/643/1036） | 单列 |
| N=1 之后的有效快照 | exit @ iteration 353，`map_epoch 536` | **有效** |
| N=2 之后的有效快照 | exit @ iteration 654，`map_epoch 999` | **有效** |
| `snapshot_completed` / `snapshot_missing` | **13 / 0** | 无失败 |
| 诊断 JSON / `snapshot_missing` 停止 | **0 个 / 未触发** | 无首次失败谓词 |
| terminal 原始快照 | 成功，`map_epoch 1795`，digest `15b732ac…b12a` | `_scaling` finite |
| OOM / CUDA OOM | **0** | 通过 |
| 120 / 140 checkpoint | 均未捕获（`missing_targets=[120,140]`） | 单独缺项 |

按预注册判定规则：

1. **未出现 `_scaling` 失败**，因此没有可报告的首次失败谓词。
2. **实际发生 N=1 与 N=2 小批次，且其后快照均成功完成**。`snapshot_completed` 只在 `validate_state`（含六字段 finite 校验）通过、渲染消费完成且 digest 未变后写入，因此支持**本轮修复版 N=1/N=2 分支**在小批量后保持 `_scaling` 有效。
3. **N=3 单列**：5 次 N=3 后也都有有效快照；这不单独证明 N=1/2 分支，但本轮 N=1/2 已独立覆盖。
4. 没有“无小批次”或“小批次后无快照”的情况。
5. `added=2` 实际出现 1 次，修复未丢点；这不是失败。
6. terminal 成功本身**不等于** strictD；见 §6。
7. 旧 M2V-R 的失败与端点结论**不因本轮改变，也不回填**。

本轮回答的是“修复版 ON 在小批量后 `_scaling` 是否仍有效”。它**不**回答旧 run 的根因、N=5 候选有效性、跨臂质量采纳或遗忘机制。

## 2. 环境与阻断检查

开工前检查（宿主环境，非沙箱推断）：

| 项 | 实测 |
|---|---|
| GPU | `NVIDIA GeForce RTX 3060 Laptop GPU`，6144 MiB；驱动 535.230.02 / CUDA 12.2 |
| 开跑前显存 | 1326 MiB 已用（含桌面），13% util |
| `torch.cuda.is_available()` | **True**，torch 2.7.1+cu118，`device_count=1` |
| ROS | noetic，`roscore`/`rosnode` 可用；开工时 11311 无可用 master |
| task-local master | `roscore -p 11331`，PID **439702**，`ROS_HOME`/`ROS_LOG_DIR` 在本运行包 `ros/` 下 |
| master 连通 | `rosnode list` 返回 `/rosout`，rc 0 |
| 运行后参数回读 | `/slam_2dgs_train/time_alignment_mode=recv`，`time_offset_sec=0.0` |

- 只管理本任务自建 PID/PGID；结束后仅终止自己的 `roscore` 进程组（PGID 439682），`port_11331_free`，未使用 `killall`/`pkill`，未触碰他人进程。
- GPU 实际可用，**不存在 GPU 不可用阻断**；未重装驱动、未重启。
- 1 Hz `nvidia-smi` 采样 147 次：峰值 **2436 / 6144 MiB**，采样最大 util **65%**（原始 CSV 中 1792587616 附近单点，其余多数采样低于此值）。这是 1 Hz 采样下界，不是设备真实峰值。
- **勘误（2026-10-21）**：本节与 `env.json` 此前把该值派生为 9%，与 `gpu_samples.csv` 的 147 个样本不符；现已按原始 CSV 重算为 65%。GPU 采样 CSV 本身、主结果与独立 review 未改动，修改前后副本见 `scaling_validation/correction/`。
- `run_stdout.log` / `run_stderr.log` 全量扫描：`out of memory`、`CUDA error`、`torch.cuda.OutOfMemoryError` 命中 **0**。

## 3. 实际命令与退出状态

按预注册顺序执行，未改参数：

```bash
/home/zcyf/anaconda3/envs/gs_env/bin/python \
  /home/zcyf/Project/2d-gaussian-splatting/scripts/tm_scaling_validation.py prepare
# rc=0

/home/zcyf/anaconda3/envs/gs_env/bin/python \
  /home/zcyf/Project/2d-gaussian-splatting/scripts/tm_scaling_validation.py dry-run
# rc=0，19 项检查全部 true

export ROS_MASTER_URI=http://127.0.0.1:11331
/home/zcyf/anaconda3/envs/gs_env/bin/python \
  /home/zcyf/Project/2d-gaussian-splatting/scripts/tm_scaling_validation.py run --execute
# rc=0
```

运行结果（`run_result_on_s0.json`）：

| 项 | 实测 |
|---|---|
| runner 返回码 | **0** |
| publish 子进程 rc | **0** |
| train 子进程 rc | **0** |
| arm status | `ok` |
| handshake | `phase=complete`、`released=true`、`published_total=11718`、`failure=null` |
| 进程墙钟 | 154.8 s（含初始化、terminal 记录与后终评；不是 139.869257 s 优化窗口） |

`prepare` 记录 `deadline_offset_sec=139.869257`、`seed=0`、identity 文件 SHA256 `8b1e0ed6…896f`、`stop_selector="invalid render tensor: _scaling"`、诊断目录 `output/s6/tmr_preflight/scaling_validation/runs/on_s0/diagnostics`。`dry-run` 的 `one_arm_only`、`same_bag_sha256`、`seed_is_zero`、`identity_copied_byte_exact`、`time_alignment_recv`、`train_env_sets_diag`、`publisher_env_unchanged` 等均为 true。

诊断环境只对 train 子进程设置；本轮没有匹配失败，因此 opt-in stop 从未请求停止。`measurement_stopped.reason` 是 `"common deadline reached before all checkpoints"`，不是诊断停止，也没有伪造 deadline 前 terminal。

## 4. 小批次与快照连接

`[EXTEND] added=N` 的 `N == len(new_xyz)`（`scene/__init__.py:1287,1402`），因此 `added` 就是 `extend_xyz` 的输入点数；`n_new<4` 时进入修复分支（`scene/gaussian_model.py:441-455`）。

[EXTEND] 行与 `events.jsonl` 的 `pointcloud_extend` 按完成顺序一一对应（两边均 610 条）。该映射用独立一致性检查验证：连续 extend 满足
`total[i] == total[i-1] + added[i]`，在无 `densify_and_prune` 间隔时 **603/603 通过、0 失败**（6 处间隔因剪枝跳过）；最后一次 `total=37397` 与 terminal `n_gaussians=37397` 一致。因此下表 iteration / `map_epoch` 可追溯。

| N | ROS 时刻 | iteration | `map_epoch` before→after | 距 deadline | 其后快照（phase / iter / epoch） | 快照距 deadline | 覆盖 |
|---:|---:|---:|---|---:|---|---:|---|
| **3** | 1792587497.763169 | 270 | 405→406 | −112.005 s | first / 297 / **448** | −108.930 s | 是 |
| **1** | 1792587506.552989 | 348 | 526→527 | −103.215 s | exit / 353 / **536** | −102.424 s | 是 |
| **3** | 1792587509.031527 | 369 | 559→560 | −100.737 s | exit / 407 / **608** | −97.267 s | 是 |
| **3** | 1792587535.556373 | 583 | 889→890 | −74.212 s | exit / 654 / **999** | −65.595 s | 是 |
| **2** | 1792587541.767775 | 635 | 970→971 | −68.000 s | exit / 654 / **999** | −65.595 s | 是 |
| **3** | 1792587542.572260 | 643 | 981→982 | −67.196 s | exit / 654 / **999** | −65.595 s | 是 |
| **3** | 1792587594.060371 | 1036 | 1592→1593 | −15.708 s | terminal / 1163 / **1795** | +2.290 s | 是 |

说明：

- N=1 之前地图非空（extend 前 25343 点，加 1 点后 `total=25344`），因此走的是“现有地图有限激活尺度中位”分支，不是空地图常数 fallback。
- N=2/3 使用新批次内部邻居的有限距离；本轮没有跳过点，`added` 与输入点数一致。
- 上表“其后快照”是事件序中该 extend 之后的第一个 `snapshot_completed`。每个快照的 `map_epoch` 均严格大于对应 extend 的 `map_epoch_after`，说明快照捕获状态覆盖了这次写入。
- N=1 的 exit 快照与 N=2/N=3 的 exit 快照都同时满足：`validate_state` 通过、渲染消费完成、digest 复核一致。
- N=3 在 iteration 583 的那次发生在该 iteration 的 first 快照之后（该快照 epoch 888 早于 extend 的 889→890），因此归属到下一个 exit 快照；没有把它误记为已覆盖。

## 5. 快照账本

13 次 `snapshot_completed`，0 次 `snapshot_missing`，诊断目录文件数 0：

| event_seq | phase | iteration | `map_epoch` | total_ms |
|---:|---|---:|---:|---:|
| 452 | first | 297 | 448 | 92.458 |
| 517 | first | 337 | 508 | 104.089 |
| 548 | exit | 353 | 536 | 118.020 |
| 628 | exit | 407 | 608 | 127.369 |
| 722 | first | 479 | 699 | 179.782 |
| 859 | exit | 543 | 830 | 207.148 |
| 874 | first | 552 | 842 | 232.198 |
| 925 | first | 583 | 888 | 253.835 |
| 1045 | exit | 654 | 999 | 289.163 |
| 1086 | exit | 677 | 1036 | 303.662 |
| 1236 | first | 772 | 1183 | 404.625 |
| 1369 | exit | 850 | 1313 | 495.834 |
| 1846 | terminal | 1163 | 1795 | 1395.732 |

- 6 个 probe 身份各自 first/exit 齐全，terminal 另计。
- `measurements.jsonl` 78 条 = 6 first + 6 exit + 66 terminal；`measurement_attempts.jsonl` 78 条，`failure_reason` 全为空。
- 没有 `snapshot_missing` 事件，因此没有 `failure_detail`、没有诊断 JSON、没有首次失败谓词可报告。空诊断目录本身就是“本轮未触发失败分支”的证据，而不是“未运行”。

## 6. 终点与 strict 语义

terminal 原生快照在 deadline 之后按设计捕获：

| 项 | 实测 |
|---|---|
| common deadline | 44308648329006 ns |
| deadline detected | 44308734580955 ns（+86.3 ms） |
| 最后 optimizer completion | 44308593985179 ns（deadline 前 **54.3 ms**） |
| capture monotonic | 44310352037431 ns（deadline 后 1.704 s，含 terminal 自身耗时） |
| terminal snapshot | 成功，`total_ms=1395.732`，`map_epoch=1795`，`iteration=1163` |
| terminal `n_gaussians` | 37397 |
| 跨 deadline map mutation | **0**；`map_mutation_after_deadline=false` |
| `overrun_contaminated` | **false** |
| `terminal_measurements_nonempty` | **true**（66 行） |
| `quality_adopt` / `strict_same_budget_quality_adopt` | true / true（manifest 字段） |
| `n_supported` / `n_D_terminal_non_null` / `n_G_non_null` | 66 / 6 / 6 |
| 120 / 140 checkpoint | 未捕获；`missing_targets=[120.0,140.0]`，reason `common deadline reached before all checkpoints` |

`terminal` 快照经过与普通快照相同的 `validate_state`，其六字段（含 `_scaling`）finite、shape、dtype、device、requires_grad 均通过；**终点 `_scaling` finite 由此成立**。生产路径不落盘快照张量，因此本轮证据是“校验通过 + digest”，不是事后重读的原始 tensor。

**成功 terminal 不等于 strictD。** 本轮 manifest 的 `strict_same_budget_quality_adopt=true` 是独立字段，来自“无跨 deadline 写、D 非空”等条件，不是从“快照成功”反推。且本轮只有 ON、没有 OFF 配对，因此：

- 不能把本轮 strict 标志写成跨臂质量采纳或同预算质量通过；
- 不能把它回填到旧 M2V-R（旧 run 的 terminal 失败、`D=null`、`strict=false` 保持不变）；
- 本轮 D/G 只作**本次单臂描述性端点**，不作因果或 M3 采纳依据。

本次单臂端点为：G（exit−first）n=6，6/6 为正，median **+1.214035 dB**，mean +1.445253 dB；D（exit−terminal，正=terminal 更低）n=6，median **0.684759 dB**，mean 1.303434 dB。它们不是本轮 `_scaling` 判定的条件，仅用于说明 terminal 测量已恢复非空。

## 7. 有效更新与必要缺项

- `optimizer_completed=1163`，全部 `in_window=true`，`out_of_bounds` 0；这是真实的优化更新，不是空转。
- 6 个 probe 身份在 exit 时 `n_updates` 分别为 2、3、2、3、3、2；离窗后的更新不单独作为质量证据。
- 未捕获 120/140 checkpoint 行；deadline 时 admitted watermark 为 119.922785 s，低于 120 目标约 77 ms。该缺项与 `_scaling` 无关，但必须保留。
- 单 ON 设计没有 OFF 臂，因此没有吞吐比 `C`、跨臂 G/D 或覆盖对照；本轮不补造。
- 输入侧仍有 queue full / stale flush 等既有现象（日志可见），不改写为本轮结论。
- stderr 另有 **81 次** `numpy.linalg` `RuntimeWarning: overflow encountered in multiply` 和 **1 次** `RuntimeWarning: invalid value encountered in multiply`（`numpy/linalg/_linalg.py:2772`，`s = (x.conj() * x).real`；两者多出现在 `[EXTEND]` 附近）。它们不是 OOM、不是 `_scaling` 校验失败，也未阻断任何快照；本轮未定位其具体调用点，作为非阻断观察保留，不能据此宣称地图尺度质量已通过。

## 8. 结论边界

1. **支持**：在本轮固定 bag/seed/预算/identity/probe 下，修复版 N=1 与 N=2 小批次实际发生，其后快照成功，`_scaling` 保持 finite；N=3 也都被后续有效快照覆盖。
2. **不支持**：旧 M2V-R 的失败谓词、`+inf` 值、唯一根因；旧 run 没有失败张量，本轮的“无失败”不能反推旧因果。
3. **不支持**：N=5 候选有效性、遗忘/质量改善、跨臂严格同预算采纳。单 ON 且无 OFF。
4. **未覆盖**：120/140 checkpoint 行、bootstrap `<4` 的同类路径、`n=1` 空地图 fallback 的真实触发。本轮 bootstrap 为常规点数，未进入该路径。
5. **方法限制**：`[EXTEND]` 与事件的连接依赖完成顺序，已用 603/603 总数一致性与终值 37397 校验；生产代码不保存快照 tensor，finite 证据来自 `validate_state` 与 `snapshot_completed`，不是离线重算。

## 9. 产物索引

运行包：`output/s6/tmr_preflight/scaling_validation/`

- 入口产物：`validation_prepare.json`、`validation_dry_run.json`、`validation_env.json`、`commands.json`
- 结果：`run_result.json`、`run_result_on_s0.json`、`run_rc.txt`、`run_stdout.log`、`run_stderr.log`
- 环境：`env.json`、`gpu_samples.csv`、`ros_params_readback.txt`、`ros/roscore_meta.json`、`ros/cleanup.txt`
- 原始事件：`runs/on_s0/model/tmr_r3/events.jsonl`、`measurements.jsonl`、`measurement_attempts.jsonl`
- terminal：`runs/on_s0/model/tmr_r3/terminal/{manifest.json,measurements.csv,train_event_summary.csv}`
- 诊断目录：`runs/on_s0/diagnostics/`（**空，0 文件**）
- 分析：`analysis/analyze_scale_v.py`、`analysis/summary.json`、`analysis/small_batches.csv`、`analysis/snapshots.csv`、`analysis/endpoint.json`、`analysis/oom_scan.json`、`analysis/warnings_scan.json`
- 交付：`delivery_manifest.json`（报告与各产物 SHA256；报告自身哈希在清单内）
- 开工基线：`pre_run_baseline/`（运行前后源码哈希一致，本次未修改源码、无需增量 patch）

## 10. 停止点

按任务要求，本轮在提交真实结果后停止。未启动 DEPTH-D、未启动 M3 四跑、未派生新的循环补跑。
