# Architect Landing Note — BACKEND-ZERO-R1

- **实验编号**：`BACKEND-ZERO-R1`（`G8 / G10 / G14 / G15 / G16 / G17`，零语义前端 `FRONT-ZERO-R2` 接入冻结后端 `B/D/G` 多种子闭环建图基准）
- **核心 SLAM 代码影响**：**`0` 行改动**（严禁修改 `train_slam.py` [维持 `7544` 行、`training()` `3059` 行、`flags=278`]、`scene/__init__.py`、`scene/gaussian_model.py`、`ros_bridge.py`、`replay_bridge.py`、`utils/*`、`scripts/stage2_m3dgr/`、`scripts/seed_d02_r1/`、`output/stage_sota/gs_a6/source/repo` 与 `/home/zcyf/Project/FAST_LIVO2_ws`）。
- **新增仓库落点（全部位于 `scripts/backend_zero_r1/` 与文档目录，单函数 `<= 120` 行）**：
  - `scripts/backend_zero_r1/__init__.py`
  - `scripts/backend_zero_r1/derive_fzero_bag.py`：调用冻结 `output/graduation/front_zero_r2/ws/devel/lib/fast_livo/front_replay`（零丢帧锁步前端）与 `scripts/front_zero_r2/causal_2dgs_server.py`（`R2_gs_relaxed` 配置）导出原生流、在两遍后处理中将 `/rgb_img` 按与 `vio.cpp:2013` 一致的 `cv2.INTER_LINEAR` 缩放至 `320×240`、将 `/cloud_registered` 与 bag 记录时间同步复位于真实传感器时钟（不含 `/clock`），在 `<= 1000 ns`（消除 `dyn_v1` JSON float64 截断）内唯一对齐冻结 `dyn_v1` 划分并计算正式 SHA-256 与标准 `tmr-v2-identity-split-v1`、`derived_bag_manifest.json`、`fixed40_eval_manifest.json`（用 `F_zero` 自身 `/aft_mapped_to_init` 按 `w2c = T_cl @ inv(T_il) @ inv(T_wi)` 计算）及 `derivation_audit.json`。
  - `scripts/backend_zero_r1/test_backend_zero_r1.py`：纯 CPU 门禁测试，校验 `F_zero` bag 无 `/clock`、SHA-256/MD5/整数 `record_index` 经 `SourceSplitIndex` 校验通过且 fail-closed、`fixed40` 零重叠零漏出、`pf1_handshake.py --plan-only`、`run_backend_zero_r1.py --dry-run` 参数一致性，以及 `eval_backend_zero_r1.py` 缺日志阻断行为。
  - `scripts/backend_zero_r1/eval_backend_zero_r1.py`：按 `--frontend` 显式绑定 `F0` / `F_zero` 输入与清单，校验三套独立泄漏日志非空且整数 `bag_record_index` + MD5 零泄漏、MD5 精确遗忘快照评估（`missing_bag_frames == 0`）、ATS 配对差、`recv` 推进、原始 ATE 与冻结 `Dynamic01 B_lio` 交叉杆臂 ATE、峰值/终点高斯数与单 PID GPU 显存遥测。
  - `scripts/backend_zero_r1/run_backend_zero_r1.py`：按反平衡顺序执行 `2 × 2 × 3 = 12` 组 `140 s @ 1.0x` 训练与端点评测（私有隔离 `roscore`、`/use_sim_time=false`、`utils.gpu_laptop_emu --vram-limit-mib 6144 --no-hw-lock` + 进程级 `nvidia-smi` 采样、`/dev/shm/backend_zero_r1/` 运行后清理）。
  - `scripts/backend_zero_r1/analyze_backend_zero_r1.py`：汇总 12 组 `mean ± SD` 与逐种子配对差、输出可视化拼图与 `research/experiments/closed/BACKEND-ZERO-R1/{summary.json,summary_table.csv}`。
- **点云颜色谱系边界声明**：`F0`（`dyn_v1`）与 `F_zero`（`R2_gs_relaxed`）均通过 `LIVMapper::publish_frame_world` 发布带像素采色的 VIO 点云，且录制端均未对测试帧点云剥离颜色；因此本轮严格声明"holdout 隔离覆盖全部 RGB 训练帧准入、缓存与历史重放"，并如实披露点云上色谱系边界，不作超边界隔离宣称。
- **CLI 标志预算**：`0` 个新核心 SLAM CLI 标志（`train_slam.py=7544`、`training()=3059`、`flags=278` 不变）。
- **Architect 结论**：`approve`。
