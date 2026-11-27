# DIAG-B — Approved Pure-CPU Preregistration (`DIAG-B0`)

2026-11-23 UTC。用户批准 Phase 1 纯 CPU 只读诊断打包方案，归属 `G14`（创新点 II / 模块 B：可信度与遗忘感知的固定预算关键帧调度，优先级 #1）。本轮严格执行 **0 GPU 训练、0 ROS 进程、0 核心 SLAM 源码改动**。

## 1. Question

在既有冻结 `TB-1 (A6 Q_clean)`、`P3 (3 seeds: tb1 & b11)` 与 `Oxford-Spires (OXF-FULL-B1-R4, 360s)` 运行产物中：
1. 单关键帧在 32 帧滑窗内的驻留迭代数、滑窗内更新数、离窗后在 `K=32` 代表池（`p=0.3`）中的回放命中次数，以及末次受训距终态空窗迭代数分布如何？
2. 终端留出帧按距末段滑窗头时间跨度（`near <= 10s / mid 10..60s / far > 60s` 及连续时间距离 $\Delta t$）是否存在质量退化梯度？
3. 在长时序列（如 360s Oxford `216` 次入池请求、`184` 次淘汰）中，代表池最终保留帧（retained in pool）与被淘汰帧（evicted from pool）所覆盖的邻近留出视角在终点 PSNR/SSIM 上是否存在系统性差异？
4. 澄清当前系统唯一缺少的真实离窗快照 $\mathrm{PSNR}_{\mathrm{leave}}$ 测量缺口，为 Phase 2 (`SCHED-*`) 设计零侵入离窗评估挂点提供精确依据。

## 2. Frozen Inputs & Arms (Read-Only)

- **Arm 1 — M3DGR D01 (`TB-1` / `a6_qc` + `P3` 3 seeds)**：
  - `a6_qc`: `output/stage_sota/gs_a6/runs/Q_clean/attempts/20261106T110636Z_a6_qc/a6_qc/model/frame_lifecycle.csv`、`history_replay_log.csv`、`model/history_replay_summary.json`、`output/stage_sota/gs_a6/runs/Q_clean/results/q_clean/per_image.csv`（`fixed40` n=40, `last_train_98` n=98）。
  - `P3` 3-seed (`seed0/1/2` `tb1` & `b11`): `output/graduation/p3/p3_summary.json` 及各 attempt 下 `frame_lifecycle.csv`、`history_replay_log.csv`、`model/history_replay_summary.json`、`endpoint_eval_strict/per_image.csv`。
- **Arm 2 — Oxford-Spires (`OXF-FULL-B1-R4`, 360s)**：
  - `output/cross_dataset/oxford_spires/runs/20261122T_oxf_full_b1_r4/model/frame_lifecycle.csv`、`history_replay_log.csv`、`model/history_replay_summary.json`、`eval_b1/nvs_and_depth/per_image.csv`（`in23` n=23, `out105` n=105, `all128` n=128）。

## 3. Metrics & Denominators

1. **关键帧预算分配与淘汰分布**（分母：全部 `split == 'train'` 准入关键帧，D01 `a6_qc`=82、Oxford R4=248）：
   - 区分滑窗内更新数 vs 离窗后回放更新数（联合 `frame_lifecycle.csv` 与 `history_replay_log.csv`）。
   - 统计 `residence_iters = exit_iter - entry_iter`、尾段空窗期 `T_final - last_iter_seen` 及代表池去向（仍在滑窗 / 池内保留 / 池淘汰 / 仅在最后窗内未离窗）。
2. **时间距离遗忘分层**（复用 [utils/forgetting_strata.py](../../utils/forgetting_strata.py) 的 `compute_distance_sec` 与 `aggregate_strata`）：
   - `window_latest_ts` 严格取终点仍在训练滑窗内关键帧的 `max(header_ts)`（同一相机 header 时钟域）。
   - 报告 `near <= 10s`、`mid 10..60s`、`far > 60s` 均值/中位数/P10（样本 < 5 标 `insufficient_sample` 不合并），以及 Oxford 60s 细分窗均值与 PSNR/SSIM 对 `distance_sec` 的 OLS 斜率。
3. **代表池保留 vs 淘汰区域覆盖对比**（分母：所有 `distance_sec > 0` 的离窗留出帧）：
   - 计算每帧留出视角与最近“最终 32 池保留关键帧”及最近“被代表池淘汰关键帧”的时间距离 / 3D 位姿距离（若可得），对比高池覆盖 vs 池淘汰区终端 PSNR/SSIM。
4. **缺口声明**：现有运行未在 `exit_iter` 渲染留出视角，$\Delta_{\mathrm{forget}} = \mathrm{PSNR}_{\mathrm{leave}} - \mathrm{PSNR}_{\mathrm{final}}$ 明确记为 `not_measured (requires Phase 2 eviction-time eval hook)`。

## 4. Budget, Stop Rule & Pass Criterion

- **预算与环境**：纯 CPU（`CUDA_VISIBLE_DEVICES=""`），使用 `/home/zcyf/anaconda3/envs/gs_env/bin/python`，单次脚本预算 `<= 10 min`，脚本与输出独立存于 `output/graduation/diag_b/`。
- **停止条件**：若任何必需输入文件不可读或字段与既定分母不闭合即停止并记 `not_measured`；禁止修改核心 SLAM 代码、禁止启动 GPU 或 ROS。
- **通过判据**：完整产出双数据集生命周期账本、时间跨度分层表与代表池淘汰对比表，所有分母与原始日志 100% 对齐，并通过独立只读 `research` 子代理审查（`docs/graduation/diag_b_review.md`）。

## 5. Roles

- **Planner / Execution**: AGY Orchestrator（依据用户批复执行）。
- **Architect**: 检查 `docs/arch/diag_b_landing.md` 与 `diag_b_checkpoint.md`（核对 0 核心代码改动）。
- **Independent Reviewer**: AGY 独立只读 `research` 子代理（独立验证数值、分母与脚本逻辑）。
