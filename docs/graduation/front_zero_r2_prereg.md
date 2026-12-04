# FRONT-ZERO-R2 预注册：Codex 勘误修复与室外 Dynamic03 轻量化长尾/2DGS 细化

- **实验编号**：`FRONT-ZERO-R2`（`G10` 对齐 `G15`，零语义双向闭环路线 Round 3）
- **状态**：`active / planned`（隔离工作副本 `output/graduation/front_zero_r2/ws`，`0` 核心 SLAM 编辑）
- **Architect 落点**：[front_zero_r2_landing.md](../arch/front_zero_r2_landing.md)
- **前序基线**：[FRONT-BASE-R1 报告](front_base_r1_report.md) · [FRONT-ZERO-R1 报告](front_zero_r1_report.md)

## 1. 待回答的科学问题

`FRONT-ZERO-R1` 证实在室内 `Dynamic01/02` 上零语义 `Z1`/`Z3` 已将真实去杆臂 ATE 降至 `0.596–0.598 / 0.599–0.600 cm`（`-61.1% / -55.1%`），并守住 `Oxford_keble_04`（`-0.50%`，0 误剔）。但在室外 `Dynamic03` 上，`Z1` 因 `zero_vio_ncc_thre=0.5` 拒收 `32.2 万` 视觉补丁，`Z2` 因盲删成熟根体素未匹配点与紧 Cauchy (`c=2.0`) 导致 `Oxford +17.36%` 失败，`Z3` 因 `alpha >= 0.85` 过于保守仅触发 `268` 次激光剔除。本轮预注册验证：
1. 修复 Codex 4 项勘误（`ERRATA-Z1..Z4`）是否保持 `Z0_parity <= 0.05 cm` 且在独立 C++/Python 单元测试中全部通过；
2. 室外放宽 VIO NCC 门限（`0.5 -> 0.25`）与轻量化 LIO 鲁棒长尾（`zero_lio_cauchy_c=3.5` 无保护 / 仅匹配点更新后残差 `> 0.15 m` 保护）能否在不触犯 `Oxford <= +3.0%`（`<= 3.7049 cm`）护栏且不破坏室内 `Dynamic01/02` 真实杆臂精度（停机门限 `<= 0.6464 / 0.6495 cm`）的前提下降低 `Dynamic03` 误差；
3. 将因果 2DGS 先验门限微调为 `zero_gs_alpha_thr=0.65`, `zero_gs_edge_thr=0.30`, `zero_gs_depth_gap=0.25`, `zero_gs_max_depth_m=25.0`，并用保守 3×3 邻域最小深度判定 `d_min - p_c.z() > gap` 及精确查询位姿 `(zero_gs_Rcw, zero_gs_Pcw)`，能否在不伤害静态 `Oxford` 的条件下提升室外先验激活率并在 4 序列上保持 `causal_violations == 0` 与 `<= 6144 MiB` 显存。

## 2. 勘误修复清单（冻结公式）

1. **`ERRATA-Z1`（`vio.cpp`）**：仅在 `zero_vio_robust` 下，先检查帧内边界、`prior_bad` 与 `final_mse`，仅当替代补丁通过全部检查后才在 `pt->obs_.size() >= 30` 时驱逐最小评分旧观测并追加新观测（`!zero_vio_robust` 保留旧逻辑确保 `Z0_parity`）。
2. **`ERRATA-Z2`（`voxel_map.cpp`）**：每次迭代于 `if (effct_feat_num_ == 0) break;` 前重置 `zero_lio_eff_weight_sum = 0.0` 与 `zero_lio_downw_frac = 0.0`；移除对未匹配点成熟根体素的盲删，仅对已匹配点按更新后 `state_` 复算点面距离 `|normal^T * p_w_final + d| > zero_lio_map_res_m` 与 `pv_prior_veto_` 置位 `pv_dynamic_mask_`。
3. **`ERRATA-Z3`（`LIVMapper.cpp` / `vio.cpp`）**：`zeroQueryPrior()` 成功时同步绑定 `(zero_gs_epoch_ns, zero_gs_Rcw, zero_gs_Pcw)`，失败或无效时清零 `zero_gs_valid` 及深度/透明度缓冲；VIO 检索使用 `zero_gs_Rcw * pt->pos_ + zero_gs_Pcw` 投影查询，消除 LIO 更新后的位姿视差。
4. **`ERRATA-Z4`（`vio.cpp` / `causal_2dgs_server.py`）**：限制 `p_c.z()` 及 3×3 邻域Rendered深度均须有限且处于 `(0.3, zero_gs_max_depth_m]`（默认 `25.0 m`），采用 `d_min_3x3 - p_c.z() > zero_gs_depth_gap` 保守判据，记录 LIO/VIO 漏斗计数器与 `alpha_p50/p90`。

## 3. 实验矩阵（固定 13 组隔离回放预算）

0. **`Z0_parity`**（1 臂，`Dynamic02`）：全参数关闭，要求与 `FRONT-BASE-R1 A_raw` 偏差 `<= 0.05 cm`。
1. **Stage 1 CPU 消融**（6 臂，`Dynamic03` + `Oxford_keble_04`，原生分辨率 `scale=1.0`, `Dynamic03 th=150`, `Oxford th=78`）：
   - `R2_ncc25`：`vio_r=true, delta=10.0, ncc=0.25, lio_r=false, map_p=false`
   - `R2_lio_tail`：`R2_ncc25 + lio_r=true, cauchy_c=3.5, map_p=false`
   - `R2_lio_tail_mprot`：`R2_lio_tail + map_p=true, map_res_m=0.15`（仅匹配点）
2. **Stage 1 胜者选择与室内停机门（2 臂，`Dynamic01` + `Dynamic02`）**：
   - 选臂规则：在严格满足 `Oxford_keble_04 <= 3.7049 cm`（`<= +3.0%` vs `A_raw 3.5970 cm`）的 Stage 1 臂中，仅当某臂的 `Dynamic03` ATE **低于 `R1 Z1_vio_robust (17.4544 cm)`** 时选作 `best_cpu`；**显式允许 `no CPU winner`**（此时基线回退为 `ncc=0.5` + `ERRATA-Z1..Z3`）。
   - 室内停机门：运行选定 CPU 基线于 `Dynamic01/02`。要求冻结交叉杆臂真实 ATE 满足 `Dynamic01 <= 0.6464 cm` 且 `Dynamic02 <= 0.6495 cm`（较 `R1 Z1` 的 `0.5964 / 0.5995 cm` 增幅 `<= +0.05 cm`）。若 `ncc=0.25` 触发室内超门限，如实记录退化并将 Stage 2 底座回退为 `ncc=0.5`（如某个安全 LIO 尾部已过 Oxford 则可保留），再进入 Stage 2。
3. **Stage 2 因果 GPU 2DGS 先验**（4 臂，4 序列，`R2_gs_relaxed`）：
   - 在已验证 CPU 底座上开启因果 2DGS：`zero_gs_alpha_thr=0.65`, `zero_gs_depth_gap=0.25`, `zero_gs_edge_thr=0.30`, `zero_gs_max_depth_m=25.0`。
   - 硬门禁：`Oxford_keble_04 <= 3.7049 cm`、`causal_violations == 0`、`peak_vram_mib <= 6144`。

## 4. `Dynamic03` 与汇总报告规范

- 统一 10 Hz 共同状态格网，严格从同一组 SE(3) 对齐残差向量计算 `ate_cm`、`ate_xy_cm`、`ate_z_cm` 并断言 `abs(ate_cm**2 - (ate_xy_cm**2 + ate_z_cm**2)) < 1e-4`。
- 对 `Dynamic03` 约 `16.2–16.4 cm` 的水平误差仅作为各消融臂的实测 XY 变化区间陈述，不宣称为不可突破的绝对下界；若 `B_lio` 与各变体均处于 `17.1–17.6 cm` 区间，如实评估室外 RTK + LiDAR 长尾物理天花板并立即衔接 Option B（后端 `B/D/G` 多种子闭环建图）。
