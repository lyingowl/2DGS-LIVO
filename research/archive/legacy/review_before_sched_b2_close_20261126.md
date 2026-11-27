# Archive of Review.md before SCHED-B2 close (2026-11-26 UTC)

> 2026-11-26 UTC：从 [review.md](../../../review.md) 迁出 `SCHED-B2` 结案前摘要，保持 [review.md](../../../review.md) 仅承载最近一轮结论 + 归档索引。

# Review.md — 当前有效审查结论（索引）

> 2026-11-14 瘦身：原 132 KB 累积正文已**逐字**归档至 [review_before_slim_20261114.md](../../../research/archive/legacy/review_before_slim_20261114.md)（更早轮次见 [review_history.md](../../../research/archive/legacy/review_history.md)）。
> 2026-11-24 UTC 瘦身：上一轮 `SCHED-B1` 审查正文已移至 [review_before_cred_d1_dens_g1_close_20261124.md](../../../research/archive/legacy/review_before_cred_d1_dens_g1_close_20261124.md)；本页仅保留最新收官轮（`CRED-D1` & `DENS-G1`，方向一纯 CPU Phase 2 收官）与历史归档索引。

## 最近一轮审查结论（`CRED-D1` & `DENS-G1` — `ACCEPT WITH ERRATA`，勘误已闭环）

在用户批准**方向一（纯 CPU / 0 GPU / 0 ROS master / 0 核心 SLAM 源码改动）**后，继 `SCHED-B1`（`G14` Module B，[DEC-049](../../../research/decisions.md#dec-049-phase-2-round-1-模块-b-纯-cpu-调度器与离线轨迹消融sched-b1独立审查结案)）完成了模块 D（`CRED-D1` / `G15`）与模块 G（`DENS-G1` / `G16`）独立纯 CPU 实现、单元测试与离线基准；两卡均由独立只读 `research` 子代理完成代码/数值/计时/口径跨文档复核并裁定 **`ACCEPT WITH ERRATA`**，所有非阻塞勘误已全数闭环（`code_metrics.py`: `train_slam.py` `7339` 行、`flags = 241`，核心 SLAM 文件 0 改动）。

- **`CRED-D1`（`G15` 模块 D）— `REV-CRED-D1` (`0b046073-3858-44d3-8254-8ebb1d137a3b`)**：[review](../../../docs/graduation/cred_d1_review.md) · [report](../../../docs/graduation/cred_d1_report.md) · [prereg](../../../docs/graduation/cred_d1_prereg.md) · [checkpoint](../../../docs/arch/cred_d1_checkpoint.md) · [dossier](../../../research/experiments/closed/CRED-D1/meta.md) · [DEC-050](../../../research/decisions.md#dec-050-phase-2-round-2-模块-d-纯-cpu-时空动态可信度模块与-d02-基准cred-d1独立审查结案)
  - `code_metrics.py` 确认 0 核心修改；[utils/cred_dynamic.py](../../../utils/cred_dynamic.py) 含 0 `torch`/CUDA/ROS、AST 最长函数 `105 <= 150`；[cred_d1_test.py](../../../scripts/cred_d1_test.py) `6/6` 单测 PASS；独审独立重跑 [run_cred_d1_bench.py](../../../output/graduation/cred_d1/run_cred_d1_bench.py) 与 `cred_d1_results.json` 最大差仅 `4.715e-13`。
  - `C1` 锚定 `DIAG-D` `Arm3a`（`<= 1.71e-5`）；`C2` 自适应协方差降静态 $\chi^2_{95}$ 误报 **`-36.44%`**（稀疏 `0.1251 -> 0.0795`）/ **`-36.29%`**（密实 `0.1679 -> 0.1070`），`uid=128` 误报降 `-85.1%`；`C4` 达稀疏 `AUROC=0.7231 / Rec@FPR5=0.2771 (2.59x) / F1=0.3311`、`78.39%` `STATE_STATIC`；固定单线程（`OMP=1, OPENBLAS=1, cv2=1`）下 `C5` 端到端 CPU **`mean=14.01 ms / P95=15.44 ms`**（独审复测 `13.72 / 15.16 ms <= 20.0 ms` PASS），静止行人 `STATE_DYNAMIC` 仅 `0.00%–14.45%`。未知动态类别与 GPU 收益仍 `not_measured`（待 `CRED-D2` 与自采 Track B；接线前须收敛 `_prev_w2c`/`_cache` 锁与补充两项单测）。

- **`DENS-G1`（`G16` 模块 G）— `REV-DENS-G1` (`54068810-5696-4c64-9bbf-7895163dfb4b`)**：[review](../../../docs/graduation/dens_g1_review.md) · [report](../../../docs/graduation/dens_g1_report.md) · [prereg](../../../docs/graduation/dens_g1_prereg.md) · [checkpoint](../../../docs/arch/dens_g1_checkpoint.md) · [dossier](../../../research/experiments/closed/DENS-G1/meta.md) · [DEC-051](../../../research/decisions.md#dec-051-phase-2-round-3-模块-g-纯-cpu-自适应增密模块与基准dens-g1独立审查结案)
  - `code_metrics.py` 确认 0 核心修改；[utils/dens_adaptive.py](../../../utils/dens_adaptive.py)（447 行）含 0 `torch`/CUDA/ROS、AST 最长函数 `61 <= 150`；[dens_g1_test.py](../../../scripts/dens_g1_test.py) `6/6` 单测 PASS；独审核验 `G1` 与 `DIAG-G` 原始锚点 `0.0` 浮点对齐（Oxford `N=644,947` / D01 `N=305,129`）、`total_n_preserved` 严格守恒及 CSV/JSON 完全一致。
  - `G2` 使 `k16 e>0.05m` 降至 **`0.00%`**；等总数守恒 `G3/G5` 将 Oxford 曲率–密度斜率 `0.304215 -> 0.575782`（$r=0.3670$），降有界总误差代理 $E_{\mathrm{bound}}$ **`-12.09%`**（Oxford `65.0486 -> 57.1813`）与 **`-9.14%`**（D01 `7.9989 -> 7.2676`）；`G4` 滤除 `100%`（`11,607`）出视域点，在 D01 checkpoint 真实梯度触发上将 **`dyn_cone_triggers` 由 `1,624 -> 0`（`-100%`）** 并保留 `93.56%`（`57,819/61,802`）高置信静态触发；20k 合并审计按独审要求并列披露无向 PCA（保护 `650`/`1,278` 弯曲边）与四元数/符号对齐法向（保护 `613`/`1,154` 弯曲边、接受 `18`/`325` 组）；CPU `init_scales_2k` P95 **`15.013 ms`**。真实 GPU 建图几何误差（`-10%`）与鬼影消除（`-30%`）仍 `not_measured`（待 `DENS-G2` 并优先完成 `dens_g1_checkpoint.md` §4 四项硬化）。

## 历史审查归档索引

| 轮次范围 | 归档文件 |
|---|---|
| `CRED-D1 & DENS-G1` 结案前（`SCHED-B1`） | [archive](../../../research/archive/legacy/review_before_cred_d1_dens_g1_close_20261124.md) |
| `SCHED-B1` 结案前（`PHASE1-DIAG`） | [archive](../../../research/archive/legacy/review_before_sched_b1_close_20261123.md) |
| `PHASE1-DIAG` 结案前（`OXF-FULL-B1-SUPP`） | [archive](../../../research/archive/legacy/review_before_phase1_diag_close_20261123.md) |
| `OXF-FULL-B1-SUPP` 及此前 | [archive](../../../research/archive/legacy/review_oxf_full_b1_supp_before_close_20261123.md) |
| `OXF-FULL-B1-HOST` 及此前索引 | [archive](../../../research/archive/legacy/review_before_oxf_full_b1_host_close_20261120.md) |
| OXF-FULL-B1及此前索引 | [archive](../../../research/archive/legacy/review_oxf_b1_cpu_fix_before_close_20261119.md) |
| FIX及此前索引 | [archive](../../../research/archive/legacy/review_oxf_full_b1_before_close_20261119.md) |
| OXF-RAM-OBS及此前索引 | [archive](../../../research/archive/legacy/review_oxf_ram_fix_before_close_20261119.md) |
| OXF-RAM及此前索引 | [archive](../../../research/archive/legacy/review_oxf_ram_obs_before_close_20261118.md) |
| R1及此前索引 | [archive](../../../research/archive/legacy/review_oxf_ram_before_close_20261118.md) |
| B0预检停及此前索引 | [archive](../../../research/archive/legacy/review_oxf_full_b0_r1_before_close_20261118.md) |
| OXF-HOLE及此前索引 | [archive](../../../research/archive/legacy/review_oxf_full_b0_before_close_20261118.md) |
| OXF-GATE/DOMAIN及结案前索引 | [archive](../../../research/archive/legacy/review_oxf_hole_before_close_20261118.md) |
| OXF-ENTRY及结案前索引 | [archive](../../../research/archive/legacy/review_oxf_cpu_before_close_20261117.md) |
