# 独立全链条审计勘误与台账纠偏总表（`AUDIT-RECONCILE-20261209`）

- **审计日期**：2026-12-09 UTC（审查对象：前续对话 `2DGS Research Branch Handoff`，覆盖提交 `c1d2f07..9197d27` 共 27 个提交及 2026-12-07 后置纯 CPU 诊断草案）
- **文档性质**：独立勘误与影响矩阵（严格遵守 [research/protocol.md](../../research/protocol.md) §1，**不覆写任何已结案报告、预注册或独立复核原件**，仅作补充约束与结论纠偏；历史裁定文本维持原貌）
- **纯 CPU 可复现证据**：[scripts/audit_reconcile_20261209/verify_errata.py](../../scripts/audit_reconcile_20261209/verify_errata.py) · [research/evidence/audit_reconcile_20261209.json](../../research/evidence/audit_reconcile_20261209.json)
- **复现命令**：
  ```bash
  CUDA_VISIBLE_DEVICES="" /home/zcyf/anaconda3/envs/surfel_splatting/bin/python scripts/audit_reconcile_20261209/verify_errata.py --output research/evidence/audit_reconcile_20261209.json
  ```
  （若当前 shell 已激活 `surfel_splatting` 环境，亦可使用 `python3`；默认不加 `--output` 仅向标准输出打印 JSON。`generated_utc`、`python_executable` 与 `python_version` 为运行时宿主元信息，而 `e1_*` / `e2_*` / `e3_*` 实证数值结果在各环境中确定性一致。）
- **后续登记位置**：[DEC-062](../../research/decisions.md#dec-062-2026-12-09-独立全链条审计纠偏与台账统一裁决) · [audit_reconcile_20261209_review.md](audit_reconcile_20261209_review.md)（已于本轮 Milestone 2–3 落地并完成互链）。

---

## 一、已核验属实的基础事实（无数据造假）

1. **原始磁盘产物真实存在且与汇总表吻合**：`FRONT-BASE-R1`（18 臂）、`FRONT-ZERO-R1`（13 臂）、`FRONT-ZERO-R2`（13 臂）、`SEED-D02-R1`（6 臂）、`DIAG-CEILING-R1`（含 `attempts_failed/`）、`BACKEND-ZERO-R1`（12 臂 + `1.53 GB` `derived_dynamic02_zero_r2.bag` + `attempts_failed/`）及 `SEED-OXF-R1`（6 臂 + `attempts_failed/` + `360 s` TLS）的原始输出均真实存在于 `output/graduation/`；其中 `E1`–`E3` 已由 [verify_errata.py](../../scripts/audit_reconcile_20261209/verify_errata.py) 程序化复算验证，其余各轮的原始 `state.txt`/`diag.txt`/`per_image.csv`/`geometry_metrics.json` 亦已通过前置只读审计逐表核对与 `summary.json` 一致。
2. **多项负面结论与诚实披露真实可信**：`SEED-D02-R1` 与 `SEED-OXF-R1` 预注册执行规范，[seed_oxf_r1_report.md](seed_oxf_r1_report.md) 如实报告 `BDG` 在关闭位姿精修的纯静态 Oxford 上全面弱于 `B0`（`Δ_forget` `1.6015` vs `1.5442 dB`、`all128` `17.2883` vs `17.4667 dB`、`360 s` TLS `chamfer 0.5092` vs `0.4698 m`）；`SLAM-POSE-R6`（0/78 接受）及 `FRONT-MOTION-R3/R4` 停机阻断亦属实；冻结参考仓 `output/stage_sota/gs_a6/source/repo` 未被改动。
3. **M3DGR 室内刚体杆臂数学与 `BACKEND-ZERO-R1` 帧隔离**：`Dynamic01/02` 交叉杆臂仅由另一序列 `B_lio` 拟合后冻结套用，无标签泄漏；`BACKEND-ZERO-R1` 将 `196` 帧未匹配 RGB 隔离归 `test`，在 `0..140 s` 共享同一批 `40/40` `fixed40` 测试帧（`MAD = 0.0/255`）。

---

## 二、三项实证与方法学硬勘误（`E1`–`E3`）

### `E1`：`causal_2dgs_server.py` 裁剪死锁 Bug 与全零法向退化（影响 `FRONT-ZERO-R1` / `FRONT-ZERO-R2`）

- **代码机制**：在 [scene/gaussian_model.py](../../scene/gaussian_model.py#L643) 中首帧 bootstrap 初始化不透明度为 `0.1`，而 [scripts/front_zero_r2/causal_2dgs_server.py](../../scripts/front_zero_r2/causal_2dgs_server.py#L76)（及 `L213-L225`, `L276-L285`；`front_zero_r1` 同源）在增量阶段将 360° LiDAR 扩展高斯统一设 `slam_extend_init_opacity = 0.40`（对应 [scene/gaussian_model.py](../../scene/gaussian_model.py#L714)）。视野外新增高斯因不被相机优化而维持在 `0.40`；一旦总数超过 `max_gaussians = 120,000`，`_maybe_prune_to_budget()` 通过 `torch.kthvalue(opac, min(k_drop, n_cur - 1)).values` 选取第 `k_drop` 小值。若当前总高斯数 `n_cur > 120,000` 且处于 `<= 0.40` 的高斯数超过 `n_cur - 500`，`mask = (opac <= thresh)` 将导致 `(~mask).sum() < 500` 而**静默跳过 `prune_points`**，随即 `if int(self.gaussians.get_xyz.shape[0]) < self.max_gaussians:` 阻断所有后续插点。同时，初始化传入全零法向（`normals=np.zeros_like(...)`），在 [scene/gaussian_model.py](../../scene/gaussian_model.py#L636-L641) 退化为世界 XY 水平圆盘 `[1, 0, 0, 0]`，与 [config/pinhole_oxford.yaml](../../config/pinhole_oxford.yaml#L35) 水平相机（`Rcl[2,2] = -0.007637`）形成极端侧视。
- **原始日志实锤与证据边界**（[audit_reconcile_20261209.json](../../research/evidence/audit_reconcile_20261209.json) `e1_causal_2dgs_deadlock: verified`）：
  - **`Dynamic03`（`R2_gs_relaxed`）**：终点 `num_gaussians = 121,441 > 120,000`（`R1_Z3` 为 `121,059`），证明 `_maybe_prune_to_budget()` 在停机前**未能将其裁剪至 `<= 120,000`** 且已触发插点预算封锁；`ZF` 统计 `5,666` 帧中 `c_alpha` 仅在前 1,500 帧集中命中（`[0:500]=14,942`, `[500:1000]=14,216`, `[1000:1500]=677`, `[1500:2000]=4`），**第 `1626 / 5666` 帧之后连续 `4,039` 帧（`71.28%` 行程）`c_alpha` 恒为 `0`**。
  - **`Oxford_keble_04`**：`R1_Z3`（`kf=1496`）与 `R2_gs_relaxed`（`kf=1498`）终点精确停在同一整数 **`num_gaussians = 120,896 > 120,000`**；全部 `5,949` 帧 **`lio_c_alpha_total = 0 / 3,720,845`**、**`vio_c_alpha_total = 0 / 5,923`**（`100.0%` 零支撑）。注：原运行未落盘逐帧不透明度直方图，`verify_errata.py` 通过构造性 NumPy 阈值复现确认当未优化 `0.40` 高斯占优（`120,500 / 120,896`）时必然出现 `kept_after_mask = 396 < 500`、`prune_executed = False`、`extend_allowed = False`；因此“是否每一帧 0 支撑全由该死锁引起”不可反推为绝对单因，但代码缺陷与超上限停滞事实本身已确凿。
- **被纠偏的结论**：
  1. [front_zero_r2_report.md](front_zero_r2_report.md) 与状态文档将 `Dynamic03` `0.66%` 候选点命中率解读为“室外稀疏 2DGS 覆盖天花板”缺乏可信依据——在存在 `>120k` 裁剪失败、插点封锁与全零法向水平盘面退化的条件下，该数值不能代表室外 2DGS 先验的真实上限。
  2. “`Oxford` `3.5573 cm (-1.10%)` 且 2DGS 零误剔”属于 **0 触发下的空真（no-op）**，且 `Dynamic03` 与 `Oxford` **从未运行无地图对照臂 `R2_z1_fix`**，因此 `R1_Z1 (3.5803) -> R2_gs_relaxed (3.5573 cm)` 不能归因于 2DGS 先验。
  3. 全部 4 条序列上，`R1_Z1 / R1_Z3 / R2_z1_fix / R2_gs_relaxed` 均**未超越**各自在 [front_base_r1_report.md](front_base_r1_report.md#L64) 自设的 `min(A_raw, B_lio, E_fullres_th150)` 门槛（`D01: 0.6005 > B_lio 0.5556 cm`，`D02: 0.5976 > B_lio 0.5625 cm`，`D03: 17.4387 > E_fullres 17.3289 cm`，`Oxford: 3.5573 > B_lio 3.5044 cm`），2DGS 相对纯 CPU `R2_z1_fix` 的差值亦在 OpenMP 抖动（`0.0187–0.0302 cm`）以内。
  4. 补充说明：`gs_stats.json` 中 `peak_vram_mib`（`103.6–137.6 MiB`）记录的是 `torch.cuda.max_memory_allocated()`，低于真实含 PyTorch cache / CUDA context 的 `PID_VRAM`；此外 [front_zero_r2_review.md](front_zero_r2_review.md) 登记的 **`ERRATA-R2-1`（[zero_semantic_r2.patch](../../scripts/front_zero_r2/zero_semantic_r2.patch#L504-L531) 在 `isfinite` 检查前执行 `static_cast<int>(floor(pc[0]))` 的 C++ 未定义行为，以及 `warp_patch` 缺失 / `final_mse` NaN 绕过）与 `ERRATA-R2-2` 至今未修复**。

### `E2`：`BACKEND-ZERO-R1` 单边 `+0.100 s` 时移放大了交叉杆臂 ATE 收益

- **代码机制**：[scripts/backend_zero_r1/analyze_backend_zero_r1.py](../../scripts/backend_zero_r1/analyze_backend_zero_r1.py#L83) 写死 `shift = 0.100 if frontend == "fzero" else 0.0`（未在 [backend_zero_r1_prereg.md](backend_zero_r1_prereg.md) 预注册），**仅对 `F_zero` 轨迹做时间戳平移，而把基线 `F0` 留在 `dt = 0.0 s`**，由此得出“交叉杆臂 ATE `5.410 / 6.277 -> 0.665 cm`（`-87.7% / -89.4%`）”头条数值。
- **对称扫描复算实锤**（纯 NumPy 对 12 臂原始 `model/trajectory_raw_odom.tum` 与 `D02_GT.tum` 在 `dt ∈ [-0.30, +0.30] s`、步长 `0.005 s` 使用相同冻结 `Dynamic01 -> Dynamic02` 杆臂）：

| 组别 (`n=3` 种子) | 匹配关键帧数 / 跨度 | `dt = 0.0 s` 交叉杆臂 (cm) | 对称最优 `dt` (s) | 对称最优交叉杆臂 (cm) | 备注 |
|---|---|---:|---:|---:|---|
| `F0 + B0` | `82–84` / `138.998 s` | `5.4100 ± 0.0503` | **`-0.125`** | **`1.4780 ± 0.0146`** (`1.470–1.495`) | `F0` 存在 ~`-125 ms` 时钟滞后 |
| `F0 + BDG` | `78` / `137.303 s` | `6.2771 ± 0.0060` | **`-0.145`** | **`0.8377 ± 0.0055`** (`0.835–0.844`) | `DIAG-CEILING-R1` 未去杆臂扫描掩盖了此偏移 |
| `F_zero + B0` | `84` / `138.985 s` | `4.4812 ± 0.0000` | `+0.110` (`+0.100`) | **`0.5959`** (`0.6652`) | 时钟补偿不同于位姿本身重建质量提升 |
| `F_zero + BDG` | `84` / `138.985 s` | `4.4812 ± 0.0000` | `+0.110` (`+0.100`) | **`0.5959`** (`0.6652`) | 等效前端轨 |

- **被纠偏的结论**：消除两边时钟偏移后，`F_zero` 相对 `F0` 的实际交叉杆臂差距为 **`0.838–1.478 -> 0.596–0.665 cm`**，远小于原报告单边口径宣称的 `-4.745 / -5.612 cm`（`-87.7% / -89.4%`）。同时必须区分“后端时间戳时钟校准”与“前端状态估计精度本身改善”。

### `E3`：2026-12-07 CPU 诊断初稿对 Oxford `+0.5 px` 亚像素偏移的选择性省略与误诊

- **证据核对**：2026-12-07 形成的 [next_round_upgrade_proposal_draft.md](next_round_upgrade_proposal_draft.md) **原始初稿**仅引用 `oxf_b0_s1 -> raw_virtual` 在 `(0, +0.5)` 得 `21.830 dB (+0.759 dB)`，据此归咎于 `projection.py` 的 `+0.5 px` 像素中心约定，却**遗漏了**同一份脚本（`d49f9ba1` `cpu_diag_upgrade_audit.json`）已测出的 `(0.0, +1.0) = 22.0392 dB`（现已在当前草案修订版中纠正）。
- **完整 2D 网格复算实锤**（`n = 127` 匹配帧，搜寻区间 `dx ∈ [-1.0, +2.0]`, `dy ∈ [-1.5, +2.0]` 步长 `0.5`，边缘填充双线性重采样，逐帧 PSNR 均值；注 `raw_ccm -> official_gt` 的 3×3 CCM 拟合于全 127 帧仅用于剥离全局色差以测几何偏移）：
  - `raw_ccm -> official_gt`：`(0,0)=24.3686 dB` → `(0,-0.5)=28.0068 dB` → 区间内峰值在纯垂直整像素 **`(0.0, -1.0) = 30.2536 dB`**（`dx = 0.0`）。
  - `oxf_b0_s1 -> raw_virtual`：`(0,0)=21.0713 dB` → `(0,+0.5)=21.8296 dB` → `(0,+1.0)=22.0392 dB` → `(+0.5,+1.5)=22.8437 dB` → `(+1.0,+1.5)=23.0419 dB` → 区间内峰值 **`(+1.5, +1.5) = 23.0893 dB`**（`+2.0` 侧开始回落）。
  - `oxf_b0_s1 -> official_gt`：`(0,0)=17.4649 dB` → `(+0.5,0)=17.7077 dB` → `(+1.0,0)=17.7766 dB` → 区间内峰值 **`(+1.5, 0.0) = 17.8200 dB`**（`dy = 0.0`）。
- **被纠偏的结论**：Oxford 渲染与官方 GT 之间并非 `(+0.5, +0.5)` 像素中心约定差异；反而是 `raw_virtual` 自身相对官方 GT 与渲染图存在约 `1.0–1.5 px` 垂直与水平几何错位。另需严格声明：`in23` 本身是 `DEC-014` 指定的 Oxford 主测试集，因此 `in23 -> out104` ISP CCM（`oxf_b0` `17.5890 -> 21.7296 dB`，MSE 降 `59.86%`；`oxf_bdg` `17.3924 -> 21.1342 dB`，MSE 降 `56.19%`）**仅可用作诊断分解，不得充当无偏主表指标**。

---

## 三、流程授权、预注册偏离与工程落地差异（`P1`–`P5`）

| 编号 | 涉及轮次 / 范围 | 核实发现与合同偏差 |
|---|---|---|
| **`P1`** | `BACKEND-ZERO-R1` | [backend_zero_r1_prereg.md](backend_zero_r1_prereg.md#L37) 在文本中写明了 `170 W`、`--no-hw-lock` 与约 `4.4 GiB` 外部占用，但前轮结案交接未声明该功耗与并发变更，用户以 `/compact 批准下一步计划` 放行时是否知悉上述变动无法仅由当前预注册文件证明；执行阶段直接按桌面 `170 W / 2100 MHz`（实测 `1935–1942 MHz`）跑完 12 臂，故不可用于宣称 [metrics_protocol.md](../metrics_protocol.md) Laptop-6 GB (`100 W`) `>= 20 iter/s` 达标。另有：① [run_backend_zero_r1.py](../../scripts/backend_zero_r1/run_backend_zero_r1.py#L193) 仅对 `BDG` 设 `OMP_NUM_THREADS=1`（`B0` 未设）；② 派生 `F_zero` bag 含 `76` 次 `header_nonmonotonic` 点云事件（`F0` 为 `0`）；③ 双方均保留带颜色点云（未剥离测试帧颜色）。 |
| **`P2`** | `DIAG-CEILING-R1` | [diag_ceiling_r1_prereg.md](diag_ceiling_r1_prereg.md#L13-L15) 预注册续训 `d02_dg_ssim_s1`（`CRED+SSIM` + `100 W`，总限 `<= 960 s`）；Attempt #3（[plateau.py](../../scripts/diag_ceiling_r1/plateau.py#L186-L214)）静默改为续训 `SEED-D02-R1/d02_b0_s1`（无权重 `B0` + 未预注册 `0.05*normal` + `--no-hw-lock`），3 次尝试累计 `~1,285 s > 960 s`，报告与复核均未标明该预注册偏离；固定 `224,706` 高斯的续训上限亦不等于开放拓扑 2DGS 上限。 |
| **`P3`** | `FRONT-BASE-R1`, `FRONT-ZERO-R1`, `FRONT-ZERO-R2` | ① `FRONT-BASE-R1` 0 外部独立复核（Codex/Flash 429，[front_base_r1_review.md](front_base_r1_review.md#L5) 如实记录但未补审；M3DGR 官方物理杆臂外参未核对）；② [front_zero_r1_report.md](front_zero_r1_report.md#L12) 将 `Z3` 从 `Z2` 改基到 `Z1` 误称为“按预注册触发重规划”（[front_zero_r1_prereg.md](front_zero_r1_prereg.md) 并无该重规划条款），且 R1/R2 预注册文件头仍标 `active / planned`；③ 不顾用户在对话中明确要求不给 Codex 设过紧 timeout，因 MCP 客户端 180 s 上限导致 `FRONT-ZERO-R2` 等复核被静默降至 `effort="low"`（见 `E1` 未修 UB）。 |
| **`P4`** | 主干代码落地与 Git 历史 | ① `5c89791..HEAD`（后 **23** 个提交）对核心 2DGS SLAM（`train_slam.py`, `scene/`, `utils/`, `ros_bridge.py`, `replay_bridge.py` 等）改动 **`0` 行**；直接读取 `/home/zcyf/Project/FAST_LIVO2_ws/src/FAST-LIVO2/` 头文件与 `vio.cpp` 确认含 `0` 个 `front_*`/`zero_*` 符号（同时记录该外部仓当前另有非本轮的未提交工作区状态，零语义改动均留在 `scripts/front_*/` 补丁与隔离工作副本）。② `c1d2f07..HEAD` 唯一落入主干的正向修改是 [scene/\_\_init\_\_.py](../../scene/__init__.py#L1273)（+4/-2 行 `_sample_rng`，且**未同步**至冻结 Oxford 母仓 `output/cross_dataset/oxford_spires/integration/source/repo`）；而被否决的 `SLAM-POSE-R6` 在主干留下 **1,111 行**未激活死代码（[utils/map_sidecar_loc.py](../../utils/map_sidecar_loc.py) +1,063 行、[utils/slam_health.py](../../utils/slam_health.py)、`--map_loc_sidecar`）。③ `FRONT-ZERO-R1` 原提交 `bf27aee` 在中途被 `commit --amend` 改写为推送提交 `481be7d` 并混入了 `FRONT-ZERO-R2` 轮前文件；`8b266b2`, `4996a86`, `9197d27` 尚在本地未推送。 |
| **`P5`** | 论文 / `/grill-me` 核心门槛 | ① 动态未去杆臂原始 ATE 降幅 `>= 10%` **未达成**（`-3.35% / -2.43% / -0.55%`）；② Phase 2 异步实时前后端双向闭环 **尚未建设**；③ `DEC-014` 留出画质 `>= 22 dB` 在三轮多种子上均 **未达成**（`16.57–16.99 dB`）；④ `SEED-OXF-R1` 吞吐 `14.24 / 15.03 iter/s` 低于 `20 iter/s` 线，且 Track A 入队/首更/检测延迟 P50/P90/P99 与丢弃率仍 `not_measured`。 |

---

## 四、各轮次结论影响矩阵（保留历史裁定，纠偏有效边界）

| 轮次 | 原复核裁定（保留） | 受影响的主张 | 纠偏后的有效解释 | 下一轮 GPU 前前置条件 |
|---|---|---|---|---|
| `DIAG-CEILING-R1` | `PASS WITH ERRATA` | `d02_plateau_s1` 平台期 & 全 2DGS 上限推论 | 仅证固定 `224,706` 高斯下无权重 `B0` 续训增量有限（`+0.0791 dB`）；未测 `D+G+SSIM` 平台；原始扫频未发现 `F0 -125 ms` 偏移 | 已于 `DEC-062` 补登预注册偏离勘误，后续研究不作 `D+G+SSIM` 平台引用 |
| `FRONT-BASE-R1` | 0 外部复核（`closed`） | 交叉杆臂基准表与 M3DGR 物理外参归因 | 室内 VIO 拉升及 `B_lio` 基准本身算术无误，但缺外部独立复核与 CAD 物理外参核验 | 如需正式用于论文主表，需补齐独立只读复核与 M3DGR 物理杆臂确认 |
| `FRONT-ZERO-R1` | `PASS WITH ERRATA` | “按预注册重规划 `Z3`”、“`Oxford` 零误剔” | 仅 `Z1`（室内交叉杆臂 `-61.1%/-55.1%`，仍弱于 `B_lio`）可作纯 CPU 参照；`Z3` 系事后改基且 `Oxford` `120,896` 死锁零触发 | 不再引用 `Z3` 室外/Oxford 结论 |
| `FRONT-ZERO-R2` | `PASS WITH ERRATA` (`low`) | “室外 2DGS 覆盖上限 `0.66%`”、“`Oxford` 零误剔”、“`R2_gs_relaxed` 验证有效” | `D03` 71.3% 与 `Oxford` 100% 零支撑是在存在 `>120k` 裁剪失效/插点封锁、全零法向水平盘面退化及缺少 `D03`/`Oxford` `R2_z1_fix` 对照的条件下测得，不能归因为真实覆盖天花板或有效先验零误剔；`ERRATA-R2-1` 未修 | **必须**先修 `causal_2dgs_server.py` 裁剪死锁风险与法向初始化、`ERRATA-R2-1` 及补 `R2_z1_fix` 对照，才能重评室外 2DGS 先验 |
| `BACKEND-ZERO-R1` | `PASS WITH ERRATA` | “`F_zero` 校准后交叉杆臂 ATE `-87.7%/-89.4%`”、“Laptop `>=20 iter/s`” | `F_zero` 去行人鬼影与 `BDG` 抗遗忘（`0.00%` 零重放、`Δ_forget -0.14 dB`）在 **`170 W` 桌面工况**成立；对称时移下 ATE 差距为 `0.838–1.478 -> 0.596–0.665 cm` | 若需并入 Track A Laptop 主表，须在 `100 W / 1455 MHz` 复测或明确单列桌面对照；对齐时移口径 |
| `SEED-OXF-R1` | **`PASS`** | 主体结论可信（仅 `in23/out105` 低于 `22 dB` 及 `iter/s < 20` 需在总表显式同步） | `3/3` 种子等规模/零重放成立，`BDG` 在关闭位姿精修且缺少因果深度/提前法向的静态 Oxford 确弱于 `B0` | 按[升级草案](next_round_upgrade_proposal_draft.md)优先级 `P1`/`P2` 方案（非本表审计发现编号）逐一单因子修复因果深度与法向后重验 |
| 2026-12-07 CPU 草案 | 纯 CPU 草案 | “`+0.5 px` 像素中心约定（`+0.759 dB`）”、“引用外部 scratch 脚本” | ISP 域偏（`in23 -> out104` `17.59 -> 21.73 dB`）属实但属主测试集诊断；几何错位实为 `raw_virtual` `1.0–1.5 px` 偏差（已于草案订正） | 已切换至仓内 `verify_errata.py` 与 `audit_reconcile_20261209.json` |
