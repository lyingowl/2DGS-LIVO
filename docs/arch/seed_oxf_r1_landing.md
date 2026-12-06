# Architect Landing Note — `SEED-OXF-R1`

- **实验编号**：`SEED-OXF-R1`（[`G8 / G5 / G14 / G15 / G16`](../../research/goal_tree.md)，Oxford Spires `keble_04` `360 s @ 1.0x` 三种子 `B0` 对 `BDG` 等规模成对闭环与 TLS 几何基准）
- **核心 SLAM 代码影响**：**`0` 行改动**（严禁修改 `train_slam.py` [维持 `7,544` 行、`training()` `3,059` 行、`flags=278`]、`scene/*`、`ros_bridge.py`、`replay_bridge.py`、`utils/*`、冻结 [`scripts/slam_pose_r1/`](../../scripts/slam_pose_r1/) 及冻结母仓 `output/cross_dataset/oxford_spires/integration/source/repo`）。
- **新增仓库落点（全部隔离于 `scripts/seed_oxf_r1/` 与文档目录，单函数 `<= 120` 行）**：
  - `scripts/seed_oxf_r1/__init__.py`
  - `scripts/seed_oxf_r1/build_seed_oxf_workcopy.py`：调用 `assemble_oxf_pose_workcopy` 生成每臂隔离工作副本后，仅对其内部的 `workcopy/scene/__init__.py` 打最小补丁，将 `PointCloudProvider._sample_pointcloud`（母仓第 `3034` 行）由无种子 `np.random.default_rng()` 绑定至基于 `slam_args.seed` 初始化的 `self._sample_rng`（与主库 `SEED-D02-R1` 修复语义完全一致）。
  - `scripts/seed_oxf_r1/run_seed_oxf_r1.py`：串行编排 `oxf_b0_s1 -> oxf_bdg_s1 -> oxf_b0_s2 -> oxf_bdg_s2 -> oxf_b0_s3 -> oxf_bdg_s3`；统一传 `OMP_NUM_THREADS=1`、`OPENBLAS_NUM_THREADS=1`、显式 `--seed {1,2,3}` 与 `--pose_refine_mode off`；通过 `governance/release_plan.json` 与 `r3_manifest.json` 校验 `1.0x / 360 s` 发布视界；从清单选定的 `B0` terminal checkpoint 读取真实 `terminal_N` 并绑定哈希；通过 `utils.gpu_laptop_emu --vram-limit-mib 6144 --no-hw-lock` + `PYTORCH_CUDA_ALLOC_CONF=expandable_segments:True` + 覆盖封装进程树的 `PidGpuMonitor` 实施显存隔离。
  - `scripts/seed_oxf_r1/eval_seed_oxf_r1.py`：先跑 fail-closed 审计（`b1_leak_watchdog`、`b1-grad-roster` [不静默覆写原始完整性状态]、`frame_identity_probe.jsonl` `recv_monotonic` 与 `untimed_probe_events == 0`、`recv_span_sec > 350 s`），再顺序执行精确 `128` 帧白色背景 `official_nvs_128`、同域 `raw_virtual_rgb`（`BGR->RGB` + 拼图）、白色背景 $\Delta_{\mathrm{forget}}$ 与离窗零重放率（关联 `history_replay_log.csv`）、`fps_log.csv` + `[ready, ready+360s)` `updates_per_sec`、强制 `6/6` 臂纯 CPU `360 s` Leica TLS（`oxford_eval_geometry.py`）、`gt-tum.txt` 零回写核验，以及缺失遥测即阻断的双阈值 VRAM 门禁（`6144 MiB` 硬上限 + `4608 MiB` 诊断记录）。
  - `scripts/seed_oxf_r1/analyze_seed_oxf_r1.py`：汇总 6 臂逐种子结果、3 组 `BDG - B0` 配对差、`mean ± SD (ddof=1) | median` 及 `GT | B0 | BDG` 可视化对比带，导出 `summary.json` 与 `summary_table.csv`。
  - `scripts/seed_oxf_r1/test_seed_oxf_r1.py`：纯 CPU 门禁单测，覆盖组装后真实 `PointCloudProvider` 两帧点云种子确定性复现与区分、6 臂命令行去重与对称线程参数校验、`b1-grad-roster` 狭义关闭排空异常白名单与越界拒绝、`untimed_probe_events` 与缺失统计 fail-closed 检查。
- **CLI 标志预算**：`0` 个新核心 SLAM CLI 标志（`train_slam.py=7544`、`training()=3059`、`flags=278` 不变）。
- **Architect 结论**：`approve`（待用户确认本轮计划后进入脚本实现、CPU 门禁与 GPU 执行）。
