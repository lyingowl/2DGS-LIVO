# `SEED-OXF-R1` · Oxford Spires `keble_04` 三种子成对闭环与几何基准预注册

- **目标节点**：[`G8`](../../research/goal_tree.md)（Oxford 3 种子主表）、[`G5`](../../research/goal_tree.md)（3 种子独立 `360 s` Leica TLS 几何）、[`G14`](../../research/goal_tree.md)（Module B 抗遗忘与离窗零重放）、[`G15`](../../research/goal_tree.md)（Module D 零语义静态可信度与低误判率）、[`G16`](../../research/goal_tree.md)（Module G 等规模自适应加密与几何效率）。
- **边界与名词定义**：
  1. 本轮完成后，如 `G8 / G14 / G15 / G16` 仍存在跨数据集、Track B 未见动态类别或 $2^3$ 全因子消融等未测项，相应目标节点维持 `open`，不作超范围结案；
  2. 本预注册中的"闭环（closed-loop）"明确界定为：**冻结因果回放输入下的在线因果建图反馈闭环**（`B/D/G` 调度—动态可信度—自适应加密实时协同）；全程固定 `--pose_refine_mode off`，定位评测严格作为**输入轨迹一致性与零回写（zero-writeback）核验**对标真值 `gt-tum.txt`。
- **核心 SLAM 源码约束**：**`0` 行改动**。严禁编辑 `train_slam.py`（维持 `7,544` 行、`training()` `3,059` 行、`flags=278`）、`scene/*`、`ros_bridge.py`、`replay_bridge.py`、`utils/*`、冻结 [`scripts/slam_pose_r1/`](../../scripts/slam_pose_r1/) 及冻结工作副本母仓 `output/cross_dataset/oxford_spires/integration/source/repo`。所有新代码位于 `scripts/seed_oxf_r1/`（单函数 `<= 120` 行）。

---

## 1. 隔离工作副本修复（`PointCloudProvider._sample_pointcloud` 随机种子绑定）

- 现状审计确认：母仓 `output/cross_dataset/oxford_spires/integration/source/repo/scene/__init__.py:3034` 仍使用无种子 `rng = np.random.default_rng()`，而 `PointCloudProvider.__init__`（同文件第 `1270–1290` 行）由 `train_slam.py:4382` 直接接收 `slam_args`。
- 因此新建 `scripts/seed_oxf_r1/build_seed_oxf_workcopy.py`：复用 `scripts/slam_pose_r1/build_oxf_pose_workcopy.py` 的 `assemble_oxf_pose_workcopy`，并仅对隔离生成的 `workcopy/scene/__init__.py` 打补丁，在 `__init__` 初始化持久生成器 `self._sample_rng = np.random.default_rng(None if _pc_seed is None else int(_pc_seed))`（读取 `getattr(slam_args, "seed", None)`）并在 `_sample_pointcloud` 中替换无种子调用。
- **接入校验（采纳 Codex #2）**：`run_seed_oxf_r1.py` 的治理组装流程必须直接调用 `assemble_seed_oxf_workcopy`（不得沿用旧 `assemble_oxf_pose_workcopy`）；启动前由纯 CPU 冒烟测试验证**组装后真实 `PointCloudProvider` 实例**：同一两帧点云输入在 `seed=1` 下两次执行采样结果完全一致，且 `seed=1` 与 `seed=2` 产生确定性差异，同时记录已消费点云 ID 以支持单调决策时钟审计。

---

## 2. 实验矩阵、对称线程控制与等规模配对合约（采纳 Codex #1、#4）

- **冻结输入**：`output/cross_dataset/oxford_spires/runs/20261119T_oxf_ram_fix/replay/`（`360 s @ 1.0x` 因果回放、`--pose_chain imu_fastlivo`、`--white_background`、`FIX_BASE_FLAGS`、`--pose_refine_mode off`、零语义标志）。
- **串行成对 6 臂**：`oxf_b0_s1 -> oxf_bdg_s1 -> oxf_b0_s2 -> oxf_bdg_s2 -> oxf_b0_s3 -> oxf_bdg_s3`：
  1. **显式种子与单条命令行开关**：修正原 `run_slam_pose_r1.py:233` 硬编码 `--seed 1` 问题，向 `train_slam.py` 明确传入唯一 `--seed {1, 2, 3}` 与 `--pose_refine_mode off`，并在 `--dry-run` 与 CPU 单测中逐条核验 6 臂解析参数；
  2. **对称线程环境**：`B0` 与 `BDG` 全部显式设置 `OMP_NUM_THREADS=1`、`OPENBLAS_NUM_THREADS=1`（消除原仅设 `BDG` 的不对称）；
  3. **真实 `terminal_N` 绑定与 `360 s` 守卫**：治理步校验并落盘回放来源 SHA/ID、`1.0x` 速率及 `360 s` 释放视界（`oxford_guard.py`: `work=419 s`, `hard=480 s`, `startup=0 s`, `grace=5 s`），要求守卫干净退出且 terminal checkpoint 与 watermark 生成于末帧释放之后；同一种子 $s$ 内，先验 `oxf_b0_s{s}` 由清单指定的唯一 terminal checkpoint 直接读取真实 `terminal_N(oxf_b0, s)`（非仅仅末尾 CSV 行），并将 checkpoint 哈希、`seed` 与 `--baseline-iter-s` 显式绑定至配对 `oxf_bdg_s{s}` 的 `--dens_g2_max_gaussians`。

---

## 3. 硬件口径与双阈值显存门禁（采纳 Codex #3）

- **GPU 平台现状（已由用户完成锁频）**：经 `nvidia-smi` 实测确认，宿主机 RTX 3060 12 GB 已由用户预置功耗限制为 **`100.00 W`**（对齐 `SLAM-POSE-R1` 笔记本功耗口径；`memory.used = 5,476 MiB`、`memory.free = 6,559 MiB`）。若实际遥测记录中 `max_graphics_clock_mhz > 1455 MHz`，报告须如实披露实际功耗锁与实测频率口径。
- **分配器与进程树双层防 OOM**：训练与评测统一通过 `utils.gpu_laptop_emu --device 0 --vram-limit-mib 6144 --no-hw-lock` 注入 `set_per_process_memory_fraction`，并附加 `PYTORCH_CUDA_ALLOC_CONF=expandable_segments:True`（已在 `torch 2.4.1+cu121` 实测 `256 -> 260 MiB` 且超限精确触发 `CUDA out of memory`）；外部配合 `PidGpuMonitor` 跟踪完整封装进程树（`oxford_guard -> b1_leak_watchdog -> gpu_laptop_emu -> train_slam.py`）。
- **双阈值与缺测即阻断**：
  - 启动前 preflight 仅核验物理空余显存余量，不因桌面未锁频误拒绝（区别于 `_check_gpu_lock_and_idle`）；
  - 训练/评测任一端若缺失显存遥测，或出现 `per_pid_peak_vram_mib > 6144.0` 或 `torch_reserved > 6144.0` 即触发硬停止；同时显式记录与对比 `torch_reserved <= 4608.0 MiB` 诊断参考线。

---

## 4. 指标口径、分母定义、通过准则与缺省规则（采纳 Codex #5、#6）

所有数值评测之前，**先执行 fail-closed 完整性与泄漏审计**：

1. **前置身份与过程门禁**：
   - `b1_leak_watchdog` 必须 `status == "clean"` 且 `leaks_detected == 0`；
   - `b1-grad-roster` 禁止任何未解析、身份冲突或 checkpoint 后 RGB 梯度事件；若存在非 RGB 的 `:cloud:` 关停排空报错，**不得静默覆写 `ledger_closed=True`**，必须保留原始 `integrity_service.json` 状态并仅当满足白名单关闭排空错误类型与时间戳落于末帧释放之后时方可在独立字段标注白名单说明；
   - `frame_identity_probe.jsonl` 必须存在、`recv_monotonic == True`、`untimed_probe_events == 0`（覆盖所有 `frame`/`drop` 行）且 `recv_span_sec > 350.0 s`；缺失探针或任一分母为空即记为 `not_measured` 并触发硬停止。
2. **视角合成（`--white_background`）**：
   - **官方 NVS-128**：必须精确覆盖唯一 `128` 个官方 ID（禁止静默截断，分别报告 `in23`、`out105`、`all128` 的 PSNR/SSIM/LPIPS，且全部有限）；
   - **同域 `raw_virtual_rgb`**：强制 `BGR -> RGB` 转换后统计 `in / out / all` PSNR、`near_black_mean` 并输出双臂拼图面板（`GT | B0 | BDG` 人工直观核验）。
3. **抗遗忘与零重放（`G14`）**：
   - 白色背景离线快照 $\Delta_{\mathrm{forget}} = \mathrm{PSNR}_{\mathrm{leave}} - \mathrm{PSNR}_{\mathrm{final}}$（报告 `mean / median / p90`，要求 `n_snapshots_evaluated == n_snapshots_logged > 0`）；
   - **离窗后零重放率**：联合 `sched_b2_leave_snapshots.jsonl` 与 `history_replay_log.csv`（按 `uid` 对齐 `iteration > leave_iteration` 分母），要求分母非零；
   - 通过参考：3 种子逐种子配对差均值 $\Delta_{\mathrm{forget}}(\mathrm{BDG}) - \Delta_{\mathrm{forget}}(\mathrm{B0}) < 0$ 且零重放率显著低于 `B0`，均值对标 `<= 1.5 dB` 目标线。
4. **等规模、有效更新率与可信度（`G14 / G15 / G16`）**：
   - `3/3` 种子满足 `terminal_N(oxf_bdg, s) <= terminal_N(oxf_b0, s)`（源自清单 checkpoint）；
   - `fps_log.csv` 正确解析 `fps` 与 `points` 列，同时由 `r4/events.jsonl` 精确统计 `[ready, ready + 360s)`（`updates_per_sec_360s`）与 `[ready, common_deadline≈419s)`（`updates_per_sec`）双窗口有效更新率并在汇总表中同时报告；
   - 全部 `BDG` 臂 `cred_d2_summary.json` 与 `cred_d2_log.csv` 必须非空，报告静态场景下 `q_mean`、`dyn_ratio` 与延迟 `P95_ms <= 20.0 ms`（诊断参考）。
5. **独立 `360 s` Leica TLS 几何（`G5 / G16`）**：
   - 强制在全部 **6 臂** 上运行纯 CPU `oxford_eval_geometry.py`（`--expected-roi-kind 360s_full_window`，ROI `geometry_b1_360s/tls_roi_360s_voxel002.npy`），完整输出 `accuracy_m`、`completeness_m`、`chamfer_mean_m` 与 `@0.05 m / @0.10 m` Precision/Recall/F1。
6. **轨迹一致性与零回写**：对比 `trajectory_raw_odom.tum` 与 `trajectory_refined.tum` 对 `gt-tum.txt` 的 `ATE`/`RPE`，强制断言 `zero_writeback_raw_eq_refined == True`。

---

## 5. 预算与结案流程

- **汇报内容**：全部单臂原始值、全 `3` 组逐种子配对差值（`BDG - B0`）、`3` 种子 `mean ± SD (ddof=1) | median`、典型代表帧视觉对比拼图及全部失败尝试（若有）原样留档。
- **时限与预算**：`6` 臂 × 约 `8.5 min`（`~7 min` 训练 + `~1.5 min` 评测与纯 CPU TLS）≈ **`51 min`**，设置硬墙钟上限 `<= 75 min`（`4,500 s`），完成后须通过 Codex 独立只读结案复核、代码健康检查与文档断链检查。
