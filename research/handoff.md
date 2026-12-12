# Handoff Note（工作交接文件）

- **交接日期**：2026-12-11 UTC · **`In flight: none`**（无残留 ROS / 前端 / 2DGS / 子代理进程）
- **仓库与分支状态**：
  - 工作目录：`/home/zcyf/Project/2d-gaussian-splatting`，分支：`code-advice-priority-implementation`。
  - 远端推送基线：`origin` = `https://github.com/lyingowl/2DGS-LIVO.git`（**严禁推送至 `upstream`** `hbb1/2d-gaussian-splatting.git`）。
  - **已推送提交**：`1974cc2`（`AUDIT-RECONCILE-20261209` / `DEC-062` 全链条审计纠偏与台账统一，已推送至 `origin/code-advice-priority-implementation`）。
  - **本次落库提交**：冻结 [`DEC-063`](decisions.md#dec-063-批准外部基线校准最终实验目标体系与路径-a-启动-oxf-geom-r1) 外部基线校准最终实验目标体系（[final_experiment_targets_20261210.md](../docs/graduation/final_experiment_targets_20261210.md)）、路径 A 首张步卡 **`OXF-GEOM-R1`**（`planned`：[落点](../docs/arch/oxf_geom_r1_landing.md) · [预注册](../docs/graduation/oxf_geom_r1_prereg.md)）、全部关联台账及本交接文件（**`0` GPU、`0` 核心 SLAM 源码改动**；`submodules/simple-knn` 仍有既有未跟踪构建产物，**切勿暂存提交**）。

---

## 一、强制前置阶段（Step 0）：接手审查与落库核验（严禁跳过）

> **用户明确要求**：接手后**必须先对已完成并宣称落库的工作与实验结果进行独立审查**，确认代码/文档确实落库、单测通过且实验结论无误，再按第二阶段的计划与指标推进后续任务。若 Step 0 发现任何落库缺失、指标矛盾或单测失败，**立即中止后续开发并先向用户汇报修复**。

### 1.1 Git 落库与核心源码红线核查

在 `/home/zcyf/Project/2d-gaussian-splatting` 依次核查：
1. `git status --short --branch` 与 `git log -n 6 --oneline`：
   - 确认 `1974cc2`（`DEC-062`）与最新 `DEC-063` / `OXF-GEOM-R1` / 交接提交均已落库（工作区除既有的 `submodules/simple-knn` 未跟踪构建产物外应为干净状态）；如尚未推送最新提交，向用户确认是否需要 `git push origin code-advice-priority-implementation`。
2. `python3 research/tools/code_metrics.py`：
   - 核对核心源码基线无未授权膨胀：`train_slam.py=7544`、`training()=3059`、`flags=278`、`ros_bridge.py=1325`、`replay_bridge.py=967`、`scene/__init__.py=2317`、`scene/gaussian_model.py=1524`、`gaussian_renderer/__init__.py=286`。
   - 确认冻结参考仓（`output/stage_sota/gs_a6/source/repo`、`output/cross_dataset/oxford_spires/integration/source/repo`）与外部基线仓（`/home/zcyf/Project/external_baselines/`）未被修改。
3. `python3 research/tools/check_links.py --list`：
   - 确认近期新建/修改的文档 **`0` 断链**（注：因宿主机 `/media/zcyf/新加卷` 当前未挂载，历史 `output/s6` 软链接会导致 `check_links.py --list` 报 `broken=28 new_broken=5`，即 `23` 个 `known_broken` + `5` 个 2026-11-14 历史外盘链接；严禁篡改历史链接或 `known_broken_links.txt`，须在恢复原外盘挂载后重跑并归零方可视作整仓链接门禁完全通过）。

### 1.2 实验结果真实性与纯 CPU 门禁复核

1. **勘误与证据脚本复跑**（须在 `surfel_splatting` conda 环境下执行，确认 `E1/E2/E3 = verified`）：
   ```bash
   /home/zcyf/anaconda3/envs/surfel_splatting/bin/python scripts/audit_reconcile_20261209/verify_errata.py
   ```
2. **Phase A 三项核心模块纯 CPU 门禁复跑**（须在 `surfel_splatting` conda 环境下执行）：
   ```bash
   OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 /home/zcyf/anaconda3/envs/surfel_splatting/bin/python scripts/cred_d2_test.py
   /home/zcyf/anaconda3/envs/surfel_splatting/bin/python scripts/dens_g2_test.py
   PYTHONPATH=/opt/ros/noetic/lib/python3/dist-packages /home/zcyf/anaconda3/envs/surfel_splatting/bin/python scripts/tests/test_sched_b1.py
   ```
   - 通过标准：三项均 `exit 0`；`cred_d2_test.py` 满足 `P95 <= 20.0 ms`（最近实测 `19.99 ms`）、`fast_dis P95 <= 10.0 ms`（`9.19 ms`）、`AUROC_g >= 0.71`（最近实测 `0.7906`）与 `Rec@FPR5 >= 0.25`。
3. **关键实验结论与台账一致性抽查**：
   - 核对 [audit_reconcile_20261209.json](evidence/audit_reconcile_20261209.json)、[audit_reconcile_20261209_errata.md](../docs/graduation/audit_reconcile_20261209_errata.md)、[seed_oxf_r1_report.md](../docs/graduation/seed_oxf_r1_report.md)、[backend_zero_r1_report.md](../docs/graduation/backend_zero_r1_report.md) 与外部基线总表 [`stage3_batch2_master_comparison_20261210.md`](file:///home/zcyf/Project/external_baselines/reports/stage3_batch2_master_comparison_20261210.md)（`28` 行 CSV），确认无漏记失败运行、无越界声明、核心数字与 `DEC-062`/`DEC-063` 完全吻合。
4. **GPU 与进程洁净核查（仅在进入 GPU 阶段前）**：
   - 确认 `nvidia-smi --query-compute-apps=pid,process_name,used_memory --format=csv` 为空（独占 GPU 0）、功耗/频率锁（`100.00 W / 210–1455 MHz`）及 `MPS 6144 MiB` 探针正常；若存在其他计算进程，先向用户确认后再继续。

---

## 二、当前总体进度与已核实边界（`DEC-062` & `DEC-063`）

### 2.1 已完成并核实落库的工作

| 阶段 / 事项 | 状态 | 关键产物与核实结果 |
|---|---|---|
| **`AUDIT-RECONCILE-20261209` (`DEC-062`)** | `closed` · 已提交并推送 (`1974cc2`) | 完成 `c1d2f07..9197d27`（27 提交）全链条审计；固化 [verify_errata.py](../scripts/audit_reconcile_20261209/verify_errata.py) + [audit_reconcile_20261209.json](evidence/audit_reconcile_20261209.json)（`E1/E2/E3 = verified`）；3 个里程碑（`M1 R3 / M2 R2 / M3 R4`）Codex 只读终审 `PASS`。 |
| **外部基线实测对标与 `DEC-063` 冻结** | `FROZEN` · 本次提交落库 | 依据 `external_baselines`（`GS-LIVM` / `GS-LIVO` / `FAST-LIVO2` / `FAST-LIO2` / `Ours`）冻结 [final_experiment_targets_20261210.md](../docs/graduation/final_experiment_targets_20261210.md)，正式替代 `DEC-014` 跨场景单一 `22.0 dB` 线，锁定 7 类协议对齐锁、8 项 Phase 0 门禁（`G0-1..G0-8`）及分层 `Candidate Min / Stretch` 指标；Track B 保持 `conditional / not_measured`。 |
| **路径 A 首张步卡 `OXF-GEOM-R1` 立项** | `planned` · 本次提交落库 | 完成 Architect 落点 [oxf_geom_r1_landing.md](../docs/arch/oxf_geom_r1_landing.md) 与预注册 [oxf_geom_r1_prereg.md](../docs/graduation/oxf_geom_r1_prereg.md)，3 轮 Codex 只读复核确认全部关键接口细节（`(H, W)` + `inf` 哨兵、原子 `SVC-D2 B3` `return_binding=True`、`--lidar_depth_max_dt 0.3`、`seed=1` 晋级门 `0.477/0.489 m`）。 |

### 2.2 真实源码落地与三项严禁沿用的旧口径（`DEC-062`）

1. **核心源码落地边界**：
   - `5c89791..9197d27`（23 个实验提交，叠加 `1974cc2` 及本次文档提交均保持 `0` 源码变更）核心 2DGS SLAM 与 `/home/zcyf/Project/FAST_LIVO2_ws/src/FAST-LIVO2/` 头文件/`vio.cpp` 改动为 **`0` 行**（零语义前端仅存于 `scripts/front_*/` 补丁与隔离工作副本）。
   - `c1d2f07..HEAD` 唯一正向核心改动为 [scene/\_\_init\_\_.py](../scene/__init__.py#L1273) `_sample_rng`（**未同步**至冻结 Oxford 母仓）；而被否决的 `SLAM-POSE-R6` `--map_loc_sidecar` 仍遗留 **1,111 行**死代码在主干（[utils/map_sidecar_loc.py](../utils/map_sidecar_loc.py) 等）。
2. **三项已纠偏误结论（后续严禁引用旧口径）**：
   - **`E1`（`FRONT-ZERO-R1/R2`）**：`causal_2dgs_server.py` 存在 `opacity=0.40` 平局裁剪失效（`D03=121,441`, `Oxford=120,896 > 120k`）与 `normals=0` 退化，且缺 `D03`/`Oxford` `R2_z1_fix` 对照与 `ERRATA-R2-1` 未修；`D03 0.66%` 与 `Oxford 0` 命中不可代表室外上限或有效先验零误剔。
   - **`E2`（`BACKEND-ZERO-R1`）**：跑于桌面 `170 W / --no-hw-lock`（非 `100 W`），对称时移下 `F0` 最优交叉杆臂 ATE 为 `0.838–1.478 cm`（vs `F_zero 0.596–0.665 cm`），严禁继续引用单边 `+0.100 s` 制造的 `-87.7% / -89.4%` 降幅。
   - **`E3`（2026-12-07 CPU 草案）**：`raw_virtual` 相对官方 GT/渲染存在约 `1.0–1.5 px` 几何错位（非 `+0.5 px`）；`in23` 为主测试集，严禁作常规校准集消耗。
3. **当前基线实测与目标节点状态**：
   - **`SEED-OXF-R1`（`closed`, `100 W`, `n=3`）**：`BDG` 压低零重放（`54.94% → 8.95%`）并守住等规模上限（`-8.0%`），但在无因果深度与未触发法向（`7000 > 5547`）下全面弱于 `B0`：`official_v320 in23 16.855` vs `16.968 dB`、`Δ_forget 1.602` vs `1.544 dB`、`TLS Chamfer 0.5092` vs `0.4698 m`、`14.24 iter/s`、`PID_VRAM 2072–2272 MiB`（`seed=1`: `oxf_b0_s1` TLS `0.477 m` / `in23 16.988 dB`；`oxf_bdg_s1` TLS `0.489 m` / `in23 16.931 dB`）。
   - **目标树状态**：`G4` 维持 `negative/withdrawn`，`G5` 维持 `closed_limited`，**`G8 / G10 / G14 / G15 / G16 / G17` 维持 `open`**。

---

## 三、第二阶段执行计划与指标（Step 0 通过后按序推进）

> **核心原则**：严格按照 [`DEC-063` 最终实验目标表](../docs/graduation/final_experiment_targets_20261210.md#六拟设最终实验目标总表target-tables) 与路径 A 顺序执行；**每次重大修改（`>= 2` 文件或 `> 40` 行）及每个阶段结案前，必须执行独立只读 Codex 复核（`sandbox="read-only"`, `effort="high"`, `timeout_s=170`，严禁降级 `low`）**。

### Step 1：`OXF-GEOM-R1` Stage 0（纯 CPU 实现与门禁，0 GPU）

严格遵循 [oxf_geom_r1_landing.md](../docs/arch/oxf_geom_r1_landing.md) 与 [oxf_geom_r1_prereg.md](../docs/graduation/oxf_geom_r1_prereg.md)：
1. **修改 `utils/causal_replay.py`**（默认全关，零破坏兼容，单函数 `<= 120` 行）：
   - 新增 `enable_causal_depth_bind=False`、`causal_cloud_cache_maxlen=64`、`threading.Lock` + 仅在 `_release()` 写入的因果点云缓存；
   - 实现 `get_lidar_depth_with_metadata(..., return_evidence=..., return_binding=..., return_cpu_points=...)`：单锁筛选 `cloud_ts <= query_ts` 且 `0 <= query_ts - cloud_ts <= max_dt`、`world -> camera` 投影生成 `(H, W)` + **`float('inf')`** 哨兵的 Z-buffer 最近面深度图（与 `ros_bridge._zbuffer_min_depth` 及 `_compute_lidar_depth_loss` `< 1e6` 判定一致），并由**同一锁定快照**原子返回 `binding['input_provenance']` 以通过 `--aux_depth_unknown_policy skip`。
2. **新增 `scripts/tests/test_causal_replay_depth.py`**：
   - 验证 `OFF` 零改动透传、未来点云拒绝、未释放点云不可见、`(H, W)` + `inf` 哨兵、Z-buffer 最近面胜出、并发点云释放下的原子 `return_binding=True` 快照一致性及 `skip` 门禁通过。
3. **新增 `scripts/oxf_geom_r1/`**（`build_oxf_geom_workcopy.py`, `run_oxf_geom_r1.py`, `eval_oxf_geom_r1.py`, `analyze_oxf_geom_r1.py`）：
   - 基于 `assemble_seed_oxf_workcopy` 构建隔离工作副本，叠加 `utils/causal_replay.py`，**仅在隔离 `workcopy/train_slam.py`** 中新增 `[OXF-GEOM-R1, experimental]` 默认关闭的 `--causal_replay_depth_bind` 并在 `workcopy/train_slam.py:4436` 接入 `dynamic_order_binding=True`（走 `scene/__init__.py:824-847, 871-876` 原子 `SVC-D2 B3` 路径）；
   - 深度臂显式传 `--lidar_depth_max_dt 0.3`，法向臂显式传 `--lambda_normal_from_iter 2500 --lambda_normal 0.05`，运行器强制 `OMP_NUM_THREADS=1`、`OPENBLAS_NUM_THREADS=1`。
4. **Stage 0 门禁（`S0-1..S0-3`）**：
   - `S0-1`：冻结基础 commit 哈希、工作副本校验与 Oxford `manifest_official_cam0_128.json` 哈希，确认运行器显式设置 `OMP_NUM_THREADS=1`、`OPENBLAS_NUM_THREADS=1`；
   - `S0-2`：跑通 `CUDA_VISIBLE_DEVICES="" /home/zcyf/anaconda3/envs/surfel_splatting/bin/python scripts/tests/test_causal_replay_depth.py` + Phase A CPU 门禁 + `code_metrics.py` + `check_links.py --list`；
   - `S0-3`：核对并锁定冻结 `SEED-OXF-R1` `seed=1` 基线（`oxf_b0_s1`、`oxf_bdg_s1`）指标与外部 `GS-LIVM Option B` (`oxf360d`) `TLS NOT MEASURED` 边界；
   - **Codex 只读复核（`effort="high"`）** 通过后，按 `DEC-063` 要求**先向用户取得执行批准与 GPU 0 独占确认**，再启动 Stage 1 首组 GPU 臂。

### Step 2：`OXF-GEOM-R1` Stage 1（`seed=1` 4 新臂串行 GPU，~34 min，上限 55 min）

在独占 GPU 0（`100.00 W / 210–1455 MHz / MPS 6144 MiB`）下串行跑通 `4` 组新臂（复用 `oxf_b0_s1`、`oxf_bdg_s1` 冻结参考）：
- `oxf_bdg_depth_s1`、`oxf_bdg_norm2500_s1`、`oxf_bdg_depth_norm2500_s1`、`oxf_b0_depth_norm2500_s1`；
- 全部执行零泄漏审计（`b1_leak_watchdog` + `b1-grad-roster` + `frame_identity_probe`）+ 纯 CPU `360 s Leica TLS` + 完整 `DEC-063` 遥测（含 `lidar_depth_loss > 0`、`normal_loss > 0`、`admitted_depth` 中位差、`in23/out105/all128`、`raw_virtual`、`Δ_forget`、`leave_PSNR`、`zero_replay`、区间均值与步级中位/P10 `iter/s`、显存三列、队列延迟）。
- **晋级 Stage 2（`seed=2, 3`）硬门**：`0` 泄漏、`0` OOM、`0` 因果违例、`PID_VRAM <= 3.0 GiB`、机制真实非零激活，且至少一组新 `BDG` 臂使 `seed=1 TLS Chamfer < 0.477 m`（胜 `oxf_b0_s1`）且 `< 0.489 m`（胜 `oxf_bdg_s1`），同时 `official_v320 in23 >= 16.931 dB`。结案须过 **Codex 只读复核（`effort="high"`）**。

### Step 3：路径 A 后续路线与 `DEC-063` 验收目标总览

1. **`P2`（Module B/G 静态解耦与每帧哨兵）**：单因子消融每帧 `compute_ego_warp_photo_l1` 哨兵滞回门控、`sched_b2_anchor_slots`（`24 -> 12`）与 `e_tol_m / split_grad_ratio`，冲击 Oxford 3 种子核心目标：
   - `official_v320 in23 >= 17.5 dB`（冲刺 `>= 18.0 dB`，超配对 `B0 >= +0.5 dB`、超 `GS-LIVM >= +1.3 dB`）；
   - `360 s TLS Chamfer <= 0.44 m`（冲刺 `<= 0.4228 m`）、`F1@0.10 >= 0.46`（冲刺 `>= 0.50`）、`N_BDG <= N_B0`；
   - `Δ_forget <= 1.2 dB`（冲刺 `<= 0.8 dB`）、`leave_PSNR_BDG >= leave_PSNR_B0 - 0.3 dB`、`zero_replay <= 5%`；
   - 步频中位 `>= 18` / P10 `>= 15 iter/s`、`CRED P95 <= 15 ms`、`PID_VRAM <= 3.0 GiB`（冲刺整卡 `<= 3.0 GB`）。
2. **`G0-4`（`D02 100 W` 同协议重标定）**：在 `100.00 W / 1455 MHz` 重测 `D02 140 s`（`fixed40 >= 17.5 dB`、框外 `>= 19.0 dB`、`Δ_forget <= 0.3 dB`、`zero_replay <= 1%`、步频中位 `>= 22 / P10 >= 18 iter/s`）与 `D02 30 s` 共同位姿跨系统对照（较 `GS-LIVM >= +1.0 dB`）。
3. **`G0-1 / G0-5 / G0-3`（跨系统配对补齐与 M2DGR 诊断）**：
   - `G0-1` 统一审计 `OMP_NUM_THREADS=1`（对比 `F_zero`/`GS-LIVM` 硬编码 `4` 线程）；
   - `G0-5` 补跑 `GS-LIVM Option B` `360 s` TLS（或明确保留 `Option A` 为非配对参考）；
   - `G0-3` 编写 `external_baselines` 独立零改动渲染器，查明 `Ours_2DGS` M2DGR 客户端 `5.88–5.97 GiB`（整卡 `6.46–6.54 GiB`）显存根因并做不间断 `1.0x` 单臂试飞。
4. **`P3` / 可选 `P4` / 清理**：`640×480` 资源试飞（`PID_VRAM <= 5,400 MiB`）；若重评 `D03` 双向闭环（`P4`），**必须先修 `G0-8`**（`causal_2dgs_server.py` 裁剪/`normals=0`/`ERRATA-R2-1` + 补 `D03`/`Oxf R2_z1_fix`）；择机清理 `SLAM-POSE-R6` 遗留 `1,111` 行 `--map_loc_sidecar` 死代码。

---

## 四、可复制给新对话的接手指令

> 请在 `/home/zcyf/Project/2d-gaussian-splatting` 的 `code-advice-priority-implementation` 分支接手。**第一步必须先执行 `research/handoff.md` 第一节（Step 0）的强制审查清单**：核对 `git status --short --branch`、`git log -n 6`、`code_metrics.py`、`check_links.py --list`，在 `surfel_splatting` conda 环境下复跑 `verify_errata.py` 及 Phase A 三项 CPU 门禁（`cred_d2_test.py` `OMP=1`、`dens_g2_test.py`、`test_sched_b1.py`），并抽查 `DEC-062` / `DEC-063` 报告与 `external_baselines` 总表，确认所有宣称的工作确已落库且实验结果无误（如发现问题立即中止汇报）。Step 0 全部确认通过后，严格按 `docs/graduation/final_experiment_targets_20261210.md`（`DEC-063`）、`docs/arch/oxf_geom_r1_landing.md` 与 `docs/graduation/oxf_geom_r1_prereg.md` 执行 `OXF-GEOM-R1` Stage 0 纯 CPU 实现与 `S0-1..S0-3` 门禁；通过 Codex 只读复核（`effort="high"`）并经用户批准执行且确认独占 GPU 0 后，再启动 Stage 1 GPU 单因子消融。重大修改与阶段结案必须交只读 Codex（`effort="high"`）复核；严禁沿用 `E1/E2/E3` 旧口径、严禁修改核心 SLAM 源码或 `submodules/simple-knn`、Track B 未自采前保持 `not_measured`。用简洁中文汇报。

---

<a id="archive-map"></a>

## Confirmed archive mapping / restored historical references

2026-11-17 UTC: user rejected the link waiver and required restoration first. Actual archive root is `/media/zcyf/新加卷/Project/2d-gaussian-splatting/output_archive_older_than_2026-11-10`; `MOVE_MANIFEST_2026-11-17.txt` explicitly records “Moved from” this repository’s output, cutoff2026-11-10,38 moved top-level entries, excluding cross_dataset/newer entries.

| Historical archive reference | Restored root-relative target |
|---|---|
| `research/archive/plan_history/plan_history_before_b6_slim.md` | `output/s6/gs_quality_q4/analysis/quality_budget_scatter.png` |
| same archive | `output/s6/gs_quality_q4/task.diff` |
| same archive | `output/s6/gs_quality_q5/analysis/next_budget_feasibility.md` |
| `research/archive/legacy/review_before_slim_20261114.md` | `output/s6/gs_budget_b4/analysis/haiku_review_evidence.json` |
| same archive | `output/s6/gs_budget_b3/analysis/haiku_review_evidence.json` |

Detailed [storage policy](protocol.md#storage-policy) unchanged: only latest full round local, old bulk external, preserve entry points/recovery/unique copies.

## 最新质量主口径（`DEC-063` 生效）

主口径保持同一轨迹留出帧的全图 `PSNR / SSIM / LPIPS`（逐帧均值并报中位数，`D01/D02=fixed40`、`Oxford=未校正 official_v320 in23`；`Oxford out105` 单列泛化、`all128` 仅汇总参考，`raw_virtual` 与动态框外仅作诊断列，严禁 `1.0x` 回放后离线追加训练）。通过门槛已由 [`DEC-063`](decisions.md#dec-063-批准外部基线校准最终实验目标体系与路径-a-启动-oxf-geom-r1) 正式替代 `DEC-014` 跨场景单一 `22.0 dB` 硬门：以 [`final_experiment_targets_20261210.md`](../docs/graduation/final_experiment_targets_20261210.md) **表 6.1** 冻结核心分协议 `Candidate Min / Stretch` 与 `G0-1..G0-8` 门禁验收，**表 6.2** 保持暂定/试飞依赖状态（历史数值与原裁定不变）。
