# `OXF-GEOM-R1` · `DEC-063` 路径 A（Phase 0 + Oxford 因果深度与提前法向单因子消融）预注册

- **实验编号 / 状态**：`OXF-GEOM-R1` · **`planned`**（已由用户于 `2026-12-10` 批准 [`DEC-063`](../../research/decisions.md#dec-063-批准外部基线校准最终实验目标体系与路径-a-启动-oxf-geom-r1) 路径 A 立项；当前尚未修改源码、未启动 GPU）
- **关联目标节点**：[`G5`](../../research/goal_tree.md)（独立表面几何）、[`G8`](../../research/goal_tree.md)（Oxford 多种子主表）、[`G14`](../../research/goal_tree.md)（Module B 调度与抗遗忘）、[`G16`](../../research/goal_tree.md)（Module G 几何自适应增密）；对标 [`final_experiment_targets_20261210.md`](final_experiment_targets_20261210.md)。
- **Architect 落点**：[`docs/arch/oxf_geom_r1_landing.md`](../arch/oxf_geom_r1_landing.md)。

---

## 一、实验边界与核心动机

1. **科学问题**：在 `SEED-OXF-R1` 中，`BDG` 相对 `B0` 在 Oxford `keble_04` `360 s @ 1.0x` 上 `Chamfer` 退让 `+3.9 cm`（`0.5092` vs `0.4698 m`）且渲染深度偏浅 `7.4–12.7 cm`，同时存在 `lidar_depth_loss = 0.0` 与 `normal_loss = 0.0`（`lambda_normal_from_iter = 7000 > 5547`）。本轮通过**严格单因子可控消融**，拆解并量化以下两条独立贡献：
   - 因子 1：**因果点云深度绑定**（`CausalReplayBridge` 启用 `--causal_replay_depth_bind` 后 `use_lidar_depth_loss` 激活）；
   - 因子 2：**提前法向一致性正则**（`--lambda_normal_from_iter 2500 --lambda_normal 0.05`）。
2. **代码隔离红线**：
   - `0` 行核心 `train_slam.py` / `scene/` / `ros_bridge.py` / `replay_bridge.py` 修改；
   - `CausalReplayBridge` 的 `enable_causal_depth_bind` 默认 `False`；工作副本 CLI 标志 `--causal_replay_depth_bind` 仅存于隔离 `workcopy`，标注 `[OXF-GEOM-R1, experimental]`；
   - 严禁修改冻结母仓 `output/stage_sota/gs_a6/source/repo` 或既有 `output/graduation/seed_oxf_r1/` 产物。

---

## 二、Stage 0：纯 CPU Phase 0 前置门禁（先于一切 GPU 运行）

| 检查项 | 对应 [`DEC-063`](final_experiment_targets_20261210.md#四phase-0-配对就绪前置门禁表blocking-prerequisites) 门禁 | 通过条件 |
|---|---|---|
| `S0-1` 线程与清单元数据 | `G0-1` | 运行器显式设 `OMP_NUM_THREADS=1`、`OPENBLAS_NUM_THREADS=1`；冻结基础 commit 哈希、工作副本校验与 Oxford `manifest_official_cam0_128.json` 哈希 |
| `S0-2` 因果深度单测 | `G0-2` | 通过 `CUDA_VISIBLE_DEVICES="" python3 scripts/tests/test_causal_replay_depth.py` 全部用例（未来 `cloud_ts > query_ts` 拒绝、未释放点云不可见、`(H, W)` + `inf` 未命中哨兵、Z-buffer 最近面胜出、原子 `return_binding=True` 单次快照绑定 `input_provenance`（并发新点云释放下仍同快照）并通过 `skip` 门禁、默认 `OFF` 零改动与并发安全） |
| `S0-3` 对照基线核验 | `G0-5` | 核对并锁定冻结 `SEED-OXF-R1` `seed=1` 基线（`oxf_b0_s1`, `oxf_bdg_s1`）指标与外部 `GS-LIVM Option B` (`oxf360d`) `TLS NOT MEASURED` 边界 |

---

## 三、Stage 1：Oxford `keble_04` `360 s @ 1.0x` 单因子消融（`seed = 1` Pilot）

- **冻结输入与硬件协议**：
  - 数据源：`output/cross_dataset/oxford_spires/runs/20261119T_oxf_ram_fix/replay/`（`360 s @ 1.0x` 因果回放、`--pose_chain imu_fastlivo --white_background --pose_refine_mode off`、`terminal_N(oxf_bdg, s1) <= terminal_N(oxf_b0, s1)`）；
  - 硬件独占：GPU 0 **无任何第三方计算进程**、`100.00 W` 功耗上限、`210–1455 MHz` 硬件锁频、`MPS 6144 MiB`（及 `torch_reserved <= 6144 MiB` + `4608 MiB` 诊断记录）、**严禁回放结束后追加任何离线优化**。
- **6 臂单因子消融矩阵（复用 `2` 组冻结基线 + 新跑 `4` 组串行 GPU 臂）**：

| 臂 ID | 基础管线 | 因果深度绑定 (`--causal_replay_depth_bind`) | 法向启用步数 (`--lambda_normal_from_iter`) | 数据来源 / 用途 |
|---|---|---|---|---|
| `oxf_b0_s1` *(ref)* | `B0` | `OFF` | `7000` (未触发) | 冻结参考（[seed_oxf_r1_report.md](seed_oxf_r1_report.md)） |
| `oxf_bdg_s1` *(ref)* | `BDG` | `OFF` | `7000` (未触发) | 冻结参考（[seed_oxf_r1_report.md](seed_oxf_r1_report.md)） |
| `oxf_bdg_depth_s1` | `BDG` | **`ON`**（CLI 显式传 **`--lidar_depth_max_dt 0.3`**） | `7000` (未触发) | **单因子 A**：仅激活因果深度监督 |
| `oxf_bdg_norm2500_s1` | `BDG` | `OFF` | **`2500`** (`lambda=0.05`) | **单因子 B**：仅提前触发法向正则 |
| `oxf_bdg_depth_norm2500_s1` | `BDG` | **`ON`**（CLI **`--lidar_depth_max_dt 0.3`**） | **`2500`** (`lambda=0.05`) | **联合臂**：因果深度 + 提前法向 |
| `oxf_b0_depth_norm2500_s1` | `B0` | **`ON`**（CLI **`--lidar_depth_max_dt 0.3`**） | **`2500`** (`lambda=0.05`) | **公平 matched `B0` 对照臂**（同几何监督下对比 `B0` vs `BDG`） |

- **必采遥测与双口径指标**（全部 `6` 臂须过 `0` 泄漏 `b1_leak_watchdog` + `b1-grad-roster` + `frame_identity_probe` 审计及纯 CPU `360 s Leica TLS`）：
  1. **机制激活证据**：`lidar_depth_loss > 0`、`lidar_bind_ok / attempt` 比例、因果边界 `0` 未来点云违规、`normal_loss > 0`（`iter > 2500`）与 `admitted_depth` 渲染深度相对 `oxf_b0_s1` 中位差（检验是否消除 `-7.4..-12.7 cm` 偏浅）；
  2. **渲染主/辅口径**：未校正 **`official_v320 in23`**（主口径）、`out105`、`all128`（PSNR/SSIM/LPIPS-VGG mean/median）及 `raw_virtual`（仅诊断参考）；
  3. **独立表面几何（`G5`）**：`360 s TLS` `Accuracy / Completeness / Chamfer mean / F1@0.05 / F1@0.10` + `terminal_N`（验证 `N_BDG <= N_B0`）；
  4. **抗遗忘与效率（`G14 / Track A`）**：`Δ_forget`、`leave_PSNR`（对比 `B0 - 0.3 dB` 护栏）、`zero_replay`、360 s 区间平均更新率与步级中位/P10 `iter/s`、`CRED P95`、`MPS 客户端 / 服务端 / 整卡 1 Hz 峰值 / PID_VRAM`，以及入队/首更延迟 `P50/P90/P99` 与队列丢弃率。

---

## 四、Stage 2：`seed = 2, 3` 多种子晋级门（Gate Criteria）

仅当 Stage 1 `seed=1` 同时满足以下全部硬门时，方提交用户或开启 `Stage 2`（`seed=2, 3`）：
1. **过程与安全硬门**：`0` 泄漏、`0` OOM、`0` 因果违例、`PID_VRAM <= 3.0 GiB`、`lidar_depth_loss` 与/或 `normal_loss` 真实非零激活；
2. **几何逆转核心门（`seed=1` 先验对比，区别于 3 种子均值）**：至少有一组新 `BDG` 臂使 `seed=1` `360 s TLS Chamfer` 严格低于同种子冻结 **`oxf_b0_s1`（`0.477 m`）** 与 **`oxf_bdg_s1`（`0.489 m`）**，且 `official_v320 in23 >= 16.931 dB`（不低于 `oxf_bdg_s1`；优胜后晋级 `seed=2,3`，届时 3 种子均值对标 [`DEC-063`](final_experiment_targets_20261210.md) `<= 0.44 / 0.4228 m` vs 3 种子 `B0` 均值 `0.4698 m`）。
3. **不隐瞒负面结果条款**：若因果深度 + 提前法向后 `BDG` 仍在 `in23` 或 `leave_PSNR` 上弱于 `oxf_b0_depth_norm2500_s1`，如实记录实证差值并在下一轮 `P2`（`anchor_slots 24 -> 12`、`e_tol_m` 静态解耦与每帧哨兵）中继续单因子定位，**严禁在同轮打包修改 `B/G` 超参混淆归因**。

---

## 五、预期资源预算与复核要求

- **Stage 0**：纯 CPU `< 5 min`（`0` GPU）。
- **Stage 1（`4` 新臂 `seed=1`）**：`4 × ~8.5 min`（训练 `~7 min` + 评测与纯 CPU `360 s` TLS `~1.5 min`）≈ **`34 min`**，硬墙钟上限 `55 min`。
- **结案门禁**：须通过独立 Codex 只读复核（`effort="high"`）、`code_metrics.py` 与 `check_links.py --list`，全部失败/超时运行原样留档。
