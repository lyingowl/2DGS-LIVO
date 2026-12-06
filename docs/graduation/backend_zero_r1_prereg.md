# BACKEND-ZERO-R1 预注册：零语义前端（`FRONT-ZERO-R2`）接入冻结后端 `B/D/G` 多种子闭环建图

- **实验编号**：`BACKEND-ZERO-R1`（`G8 / G10 / G14 / G15 / G16 / G17`）
- **状态**：`active / planned`（`0` 核心 SLAM 修改，零语义，脚本隔离于 `scripts/backend_zero_r1/`）
- **Architect 落点**：[backend_zero_r1_landing.md](../arch/backend_zero_r1_landing.md)
- **前序基线**：[SEED-D02-R1 报告](seed_d02_r1_report.md) · [FRONT-ZERO-R2 报告](front_zero_r2_report.md)

## 1. 待回答的科学问题

1. **Q1（端到端闭环影响 `F_zero` vs `F0`）**：将经过验证的零语义前端 `FRONT-ZERO-R2`（`R2_gs_relaxed`：原生 `640×480` VIO Cauchy/NCC + 因果 2DGS 先验剔除 + `handleVIO` 精确图像时间戳位姿发布，室内去杆臂 ATE `-55.20%`、原始 ATE `-2.43%`）接入冻结 `2DGS` 后端（`320×240`、500 点、`train_slam.py` 零改动）后，相比既有 `F0`（`SEED-D02-R1` 原始前端输入）在 3 种子下如何影响静态留出建图质量（`fixed40` 全图 / 框外 PSNR、严格背景 SSIM、LPIPS）、离窗抗遗忘 $\Delta_{\mathrm{forget}}$、零重放率、更新率及定位 ATE/RPE？
2. **Q2（零语义前端下 `BDG` vs `B0` 后端效果与可重复性）**：在 `F_zero` 输入与同 `(frontend, seed)` 等终点高斯上限约束（`terminal_N(bdg) <= terminal_N(b0)`）下，冻结后端 `BDG`（`Module D + Module B + Module G`）相对 `B0` 能否稳定保持降低 $\Delta_{\mathrm{forget}}$ 与零重放率、提升有效更新率与 `outside_box_psnr` / 前景去鬼影能力？

## 2. Stage 0：`F_zero` 确定性派生包与预检门

- 使用冻结 `output/graduation/front_zero_r2/ws/devel/lib/fast_livo/front_replay` 与 `scripts/front_zero_r2/causal_2dgs_server.py --profile m3dgr`（`R2_gs_relaxed` 参数：`scale=1.0`, `th=150`, `front/publish=true`, `zero_vio_robust=true`, `ncc=0.5`, `zero_gs_alpha_thr=0.65`, `gap=0.25`, `edge=0.30`, `max_depth=25.0`），确定性锁步回放 `Dynamic02.bag`（`max_duration_sec=150.0`）并录制 `/rgb_img /aft_mapped_to_init /cloud_registered`（严禁录制 `/clock`）。
- 两遍派生后处理将 `/rgb_img` 从 `640×480` 用 `cv2.INTER_LINEAR` 缩放至 `320×240`，按消息真实传感器纳秒时序恢复单调 bag 记录时间 `t` 与 `/cloud_registered` 传感器时间戳（VIO 彩色云绑定当帧 `vio_ns`，LIO 云绑定下一 VIO 帧时间），计算完整 `bag_sha256` 并写入 `output/graduation/backend_zero_r1/input_fzero/`：
  - `derived_bag_manifest.json`（`tmr-pf1-bag-manifest-v1`，三路话题覆盖 `>= 140 s`，`startup_prefix` 显式核验每路 `>= 2` 条及零时差配对）；
  - `identity_split.json`（`tmr-v2-identity-split-v1`，在 `<= 1000 ns` 容差内精确唯一对齐冻结 `dyn_v1` `identity_split.json` 以兼容 JSON `float64` 截断，含真实 `bag_sha256`、`record_index` 与 `image_md5`；任何未匹配原帧标记并归入 `test` 保守隔离）；
  - `fixed40_eval_manifest.json`（全部 40 个 `fixed_ordinal` 由 `F_zero` 自身 `/aft_mapped_to_init` 于 `abs_dt_ns == 0` 计算 `w2c = T_cl @ inv(T_il) @ inv(T_wi)`）。
- 预检硬门：
  1. `rgb_count >= 2950` 且 `rgb_count == odom_count == rgb_exact_odom_pairs`，`state.txt` 轨迹 ATE 与 `FRONT-ZERO-R2/Dynamic02/R2_gs_relaxed` 差异 `<= 0.15 cm`；
  2. `40/40` `fixed40` 唯一匹配且 RGB-odom 硬件时间戳差 `max_abs_dt_ns == 0`，且 resized `320×240` 与冻结 `gt_export/gt/fixed_*.npy` 预处理一致（`max MAD <= 5.0`）；
  3. 记录 `OdomDeSawtoothFilter(25 ms)` 对 `F0` 与 `F_zero` 的保留率迹线；
  4. 纯 CPU `test_backend_zero_r1.py` 全项通过后才允许启动 GPU 训练。

## 3. 实验矩阵（反平衡 `2 × 2 × 3 = 12` 组，每组 `140 s @ 1.0x`）

- 因子：`Frontend ∈ {F0 (derived_dynamic02.bag), F_zero (derived_dynamic02_zero_r2.bag)}` × `Backend ∈ {B0 (d02_fix_b0), BDG (d02_fix_bdg)}` × `Seed ∈ {1, 2, 3}`。
- 同 `(frontend, seed)` 始终先跑 `B0` 得 `terminal_N(B0)` 与 `median_iter_s(B0)`，再将 `BDG` 的 `--dens_g2_max_gaussians` 锁定为 `terminal_N(B0)`。
- 跨种子反平衡顺序以消除时间/热漂/后台负载混杂：
  - `seed=1`：`f0_b0_s1 -> f0_bdg_s1 -> fzero_b0_s1 -> fzero_bdg_s1`
  - `seed=2`：`fzero_b0_s2 -> fzero_bdg_s2 -> f0_b0_s2 -> f0_bdg_s2`
  - `seed=3`：`f0_b0_s3 -> f0_bdg_s3 -> fzero_b0_s3 -> fzero_bdg_s3`

## 4. 硬件声明、核查口径与硬门禁

- **硬件与后台显存披露**：宿主机 GPU 0 为桌面未锁频 RTX 3060（`170 W / 2100 MHz`），当前存在外部桌面进程长期占用约 `4.4 GiB` 显存（基线整卡约 `5.4 / 12.3 GiB`）。全部 12 组训练与评测通过 `utils.gpu_laptop_emu --device 0 --vram-limit-mib 6144 --no-hw-lock` 强制进程级 CUDA 分配器 `6144 MiB` 上限，并由 1 Hz 进程级 `nvidia-smi` 采样实时记录 `per_pid_peak_vram_mib` 与整卡剩余显存/利用率；吞吐与显存结论严格限定于上述实测桌面工况，并用 `F0` 组对照历史 `SEED-D02-R1`（`100 W / 1455 MHz`）。
- **硬门禁（任一触发即停并留档）**：
  - 每次训练使用全新独立私有 `roscore`（`/use_sim_time=false`），校验 `recv` 单调推进 `> 135 s`；
  - `leaks == 0`（要求 `frame_lifecycle.csv`、`frame_identity_probe.jsonl`、`r4/events.jsonl` 三文件均非空且以整数 `bag_record_index` + MD5 全核）；
  - `40/40` `fixed40` PSNR/SSIM/LPIPS 全部有限、`missing_bag_frames == 0`、`n_snapshots_evaluated == n_snapshots_logged > 0`；
  - `trajectory_refined == trajectory_raw_odom`（`0` 位姿回写）、`torch_reserved <= 4608 MiB`、`per_pid_peak_vram <= 6144 MiB`、`terminal_N(BDG) <= terminal_N(B0)`、`F_zero` 已消费帧 RGB-odom 时差 `== 0 ns`。
- **指标报告**：完整报告 `2 × 2` 各单元 3 种子 `mean ± SD`（`ddof=1`）与中位数、4 组核心配对差及相对 `DEC-014` `22.0 dB` 线差值；同时报告 `peak_N` 与 `terminal_N`、`raw` 与 `Dynamic01 B_lio` 交叉杆臂 ATE、以及 `F0` 与 `F_zero` 共同/各自有效时长覆盖边界。
