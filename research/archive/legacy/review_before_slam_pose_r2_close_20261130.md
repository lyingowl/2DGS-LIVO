# 独立审查索引（Review）

> 本文件仅保留最新一轮独立审查结论及历史归档索引；更早详细审查记录位于 `research/archive/legacy/`（详见下方索引及 [更早历史](../../../research/archive/legacy/review_history.md)）。

## 最新一轮审查：`REV-SLAM-POSE-R1`

- **审查对象**：`SLAM-POSE-R1`（动态 `M3DGR Dynamic02` 4 臂 `140 s` + 静态 `Oxford Spires keble_04` 2 臂 `360 s`，`seed=1`，`100.0 W / 1455.0 MHz` + `6144 MiB`，在线可微 SE(3) `PoseRefiner`、`TrajectoryBridge`/ATE+RPE、`--cred_d2_raw_cadence`、scale clamp & `--white_background`）与 7 次留档尝试
- **审查结论**：**`PASS`**（零阻塞报告勘误，附 5 项非阻塞记录 `PR1-E1..PR1-E5`；[完整审查](../../../docs/graduation/slam_pose_fix_review.md) · [DEC-058](../../../research/decisions.md#dec-058-slam-pose-r1-结案与-occlusion01-正式作废)）
- **核心核查**：
  1. **原始产物、TUM 定位重算、零泄漏与一手视觉面板审计**：直接核验全部 6 臂 `terminal_*.pth`、重算 `model/trajectory_{raw_odom,refined}.tum` 对照 `D02_GT.tum` 与 `gt-tum.txt` 的刚体 Umeyama `ATE`/`RPE`、独立扫描 `frame_lifecycle.csv` + `r4/events.jsonl` + `leak_watchdog_status.json`、`cred_d2_log.csv`、`fps_log.csv`、`gpu_telemetry_summary.json` 及 `7/7` 留档尝试，与报告/检查点 100% 一致；**6/6 臂 `0` 泄漏、`hard_stops=[]`、`external_hw_lock 100.0 W / 1455.0 MHz`、`torch_reserved <= 4,592 <= 4,608 MiB`、`CRED-D3 P95 = 12.81–14.63 ms <= 20 ms`**。一手核查渲染面板确认：`D02` `d02_fix_bdg_pose` 在零语义先验下可见消除 `d02_fix_b0` 烘焙的行走人影鬼影；`Oxford` 砖墙锐利且阴天天空零黑洞（`official_nvs_128 +4.49/+5.00 dB`, `raw_virtual_rgb 20.39/20.47(in) dB`, `PoseRefiner 247/248 [99.6%]`）。
  2. **代码健康与纯 CPU 门禁核查**：`code_metrics.py` 实证 `train_slam.py=7516`、**`training()=3060 <= 3072 (-12` 净缩)**、`flags=271`（`15/15` `[SLAM-POSE-R1, experimental]` 默认关闭）、`ros_bridge=1325`/`replay_bridge=967`/`gaussian_renderer=286`/冻结 `A6` `0` 改动、`scene/__init__=2229`、`scene/gaussian_model=1523 [_merge=158]`、`utils=51`、`scripts=391`；AST `max_fn_len <= 139 <= 150`，`traj_eval.py` 纯 NumPy/SciPy；`slam_pose_bridge_test.py` `5/5`、`slam_pose_r1_test.py` `4/4` PASS。
  3. **非阻塞记录（`PR1-E1..PR1-E5`）与诚实边界**：`PR1-E1`（`oxf_fix_bdg_pose` `n=247` vs 严格计时 `n=243` `q_mean=0.8801`）；`PR1-E2`（报告 §2.1 L55 Stage 2 参考 `d02_bdg3` med/pooled 笔误）；`PR1-E3`（透明 `D02` 日程回调、`tls_360s: not_run` 及 `eval_oxf_pose_r1.py` `_parse_fps` 列名待修）；`PR1-E4`（`550k` 室外高斯 `PoseRefiner` `268.7 ms/次`，建议室外 `steps=4–5`、室内 `--pose_refine_mode window`）；`PR1-E5`（`oxf_fix_b0` `4,592 MiB` 紧贴 `4,608` 上限）。确认 `Occlusion01` 作废与 `Varying-illu01` 排除无误，**`G4 / G8 / G10 / G14 / G15 / G16 / G17` 如实维持 `open`**。

## 历史审查归档索引

| 归档范围 | 归档文件 |
|---|---|
| `SLAM-POSE-R1` 结案前（Phase B `STAGE2-M3DGR`） | [archive](../../../research/archive/legacy/review_before_slam_pose_r1_close_20261129.md) |
| `STAGE2-M3DGR`（Phase B）结案前（Phase A `CRED-D3 / DENS-G3`） | [archive](../../../research/archive/legacy/review_before_stage2_m3dgr_close_20261128.md) |
| `PHASE-A`（`CRED-D3 / DENS-G3`）结案前（`PHASE2-DBG`） | [archive](../../../research/archive/legacy/review_before_phase_a_close_20261126.md) |
| `PHASE2-DBG`（`CRED-D2 / DENS-G2 / BDG`）结案前（`SCHED-B2-R3`） | [archive](../../../research/archive/legacy/review_before_phase2_dbg_close_20261126.md) |
| `SCHED-B2-R3` 结案前（`SCHED-B2-R2` 单因素消融） | [archive](../../../research/archive/legacy/review_before_sched_b2_r3_close_20261126.md) |
| `SCHED-B2-R2` 结案前（`SCHED-B2` Stage 1 & 并行 4 线） | [archive](../../../research/archive/legacy/review_before_sched_b2_r2_close_20261126.md) |
| `SCHED-B2` 结案前（`CRED-D1 & DENS-G1`） | [archive](../../../research/archive/legacy/review_before_sched_b2_close_20261126.md) |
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
