# SEED-D02-R1 · D02 三种子（seed=1,2,3）B0 对 BDG 成对基准与点云抽样种子修复

G8、G14、G15、G16。用户批准在同一轮完成在线点云抽样随机种子修复与 D02 三种子成对实验。固定 D02（`derived_dynamic02.bag`，11,196 条记录，140 秒 1×）、2DGS、500 点写入门槛、FAST-LIVO2 原始里程计（`pose_chain=imu_fastlivo`）、`--slam_scale_clamp`（0.25 m）与 `--slam_latest_cloud_max 4`，保持 `--pose_refine_mode off`、`--credible_edge_l1` 关闭、`--map_loc_sidecar` 关闭，硬件维持 `100 W / 1455 MHz` 与 `6144 MiB` 限制。

**唯一源码修复**。将 `scene/__init__.py` 中 `PointCloudProvider._sample_pointcloud` 原无种子的 `np.random.default_rng()` 绑定至基于 `slam_args.seed` 初始化的持久生成器 `self._sample_rng`；不修改 `train_slam.py`（维持 7,544 行、`training()` 3,059 行、278 个参数）。

**三种子成对设计（`seed = 1, 2, 3`，共 6 次训练 + 6 次端点评测）**。对每个种子 $s \in \{1, 2, 3\}$：
1. 先运行 `d02_b0_s{s}`（`d02_fix_b0` 配置 + `--seed {s}`，不设 `--dens_g2_max_gaussians`）及完整 `eval_stage2_m3dgr.py` 端点评测（含 `fixed40` 全图/框外 PSNR/SSIM/LPIPS、全部离窗快照遗忘 $\Delta_{\mathrm{forget}}$ 与原始轨迹 ATE/RPE）；
2. 读取该种子 `d02_b0_s{s}` 终点高斯数 `terminal_N(b0, s)` 与中位更新率 `median_iter_s(b0, s)`，作为同种子 `d02_bdg_s{s}`（`d02_fix_bdg` 配置 + `--seed {s}`）的 `--dens_g2_max_gaussians` 与 `--baseline-iter-s`，严格保证每个种子内等高斯上限配对（`terminal_N(bdg, s) <= terminal_N(b0, s)`）。

**核查口径与晋级参考**。汇报每个种子原始值、逐种子配对差值（`BDG - B0`）及 3 种子 `mean ± SD`（`ddof=1`）与中位数：
1. **抗遗忘与回放覆盖（G14）**：3 种子配对差值均值 `Δ_forget(BDG) - Δ_forget(B0) < 0`（要求 `n_snapshots_evaluated == n_snapshots_logged > 0`、`missing_bag_frames == 0`），并降低离窗零回放比例，同时对标 `<= 1.5 dB` 目标；
2. **等规模与在线效率（G14/G16）**：全部 3 个种子满足 `terminal_N(bdg, s) <= terminal_N(b0, s)`；3 种子 `[ready, ready+140s)` 完成账本 `updates_per_sec` 中位数 `>= 20.0 次/s` 且相对同种子 `B0` 均值变化 `>= -10%`；
3. **留出画质与 `DEC-014` 账本（G8/G10）**：完整报告 `fixed40` 全图 PSNR/SSIM/LPIPS（要求 40 帧 LPIPS 全部有限）、`outside_box_psnr`、`strict_bg_ssim`、`inside_box_psnr` 的 3 种子 `mean ± SD` 及距 `DEC-014` `22.0 dB` 绝对线差值；
4. **资源与隔离门禁**：6 组训练与评测整卡峰值显存均 `<= 6144 MiB`（`0` OOM）、`leak_audit` 均为 `clean`（`0` 泄漏）、`trajectory_refined == trajectory_raw_odom`（`0` 回写）；每种子记录 `cred_d2` P95（上限 20 ms 诊断，不因单种子超限中止后续种子），全部失败尝试与负结果原样留档。

**预算与收口**。单个受控 `systemd --user` 服务（`seed-d02-r1.service`）顺序执行，**GPU 总预算 ≤26 分钟（1,560 秒）**，完成后由独立只读复核与代码健康/链接检查收口并提交 Git。
