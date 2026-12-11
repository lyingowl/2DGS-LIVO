# BACKEND-ZERO-R1 · closed

- **目标节点**：`G8`, `G10`, `G14`, `G15`, `G16`, `G17`（均 truthfully 维持 `open`，见下方范围边界）
- **核心问题**：
  1. 将经过验证的零语义前端 `FRONT-ZERO-R2`（`R2_gs_relaxed`）接入冻结 `2DGS` 后端，相比旧前端 `F0` 如何改变 `D02` 三种子闭环建图质量、抗遗忘、速率与轨迹精度？
  2. 在 `F_zero` 与等终点高斯数上限约束下，后端 `BDG` 相对 `B0` 能否稳定降低遗忘率与零重放率并抑制动态鬼影？
- **实验矩阵**：反平衡 `2 × 2 × 3 = 12` 组（`{F0, F_zero} × {B0, BDG} × {seed=1, 2, 3}`，`M3DGR Dynamic02` `140 s @ 1.0x`，`320×240`，`500` 点，`6,144 MiB` 进程级显存上限，零语义检测器）。
- **核心 SLAM 改动**：**`0` 行**（`train_slam.py=7544`、`training()=3059`、`flags=278` 零修改；全部新增脚本位于 [scripts/backend_zero_r1/](../../../../scripts/backend_zero_r1/)，AST 最长函数 `98 <= 120` 行）。
- **文档与产物**：
  - 预注册：[backend_zero_r1_prereg.md](../../../../docs/graduation/backend_zero_r1_prereg.md)
  - Architect 落点：[backend_zero_r1_landing.md](../../../../docs/arch/backend_zero_r1_landing.md)
  - 报告：[backend_zero_r1_report.md](../../../../docs/graduation/backend_zero_r1_report.md)
  - 独立复核（Codex Round 4 `PASS WITH ERRATA`）：[backend_zero_r1_review.md](../../../../docs/graduation/backend_zero_r1_review.md)
  - 汇总数据：[summary.json](summary.json) · [summary_table.csv](summary_table.csv)
- **状态**：`closed`（`12/12` 臂训练与加固评测均 `exit=0`，`hard_stops_count=0`，`leaks=0`，`unresolved_count=0`，`0` 残留进程）。

## Launch ledger
| # | UTC | Step | Outcome |
|---|---|---|---|
| 1 | 2026-12-05 | Preregistration, Architect landing, initial runner/eval/CPU tests | `planned` |
| 2 | 2026-12-05 | Stage 0 attempt #1 (`fastlivo_mapping + rosbag play --rate 0.5`) dropped frames during 13.463 s CUDA JIT compile stall -> switched cleanly to deterministic lockstep `front_replay` + 2-pass restamp (`2,992` exact `0 ns` RGB/Odom pairs, `5,984` clouds, `149.525 s`, ATE diff `0.0057 <= 0.15 cm`, `MAD=0.0/255`, `unmatched_heldout=196` isolated to `test`) | `passed` |
| 3 | 2026-12-05 | Failed attempt `attempts_failed/f0_b0_s1_attempt1` (`rc=1`, 0 optimizer steps due to `_build_r3_manifest` missing `frozen_train_md5s`); fixed via `build_r3_manifest("d02_b0", ...)` and archived | `archived` |
| 4 | 2026-12-05 | Counterbalanced 12-arm GPU training (`2 × 2 × 3`, `140 s @ 1.0x`, `6,144 MiB` cap) + hardened re-evaluation (`12/12` `exit=0`, `leaks=0`, `unresolved_count=0`, `untimed_probe_events=0`, `recv_monotonic=True`, `hard_stops_count=0`, `F_zero` `max_abs_sync_delta_ms=0.0`) | `passed` |
| 5 | 2026-12-05 | Visual strip inspection (`fixed_11`, `fixed_17`) + 4-round Codex closure review (`FAIL` x3 -> **`PASS WITH ERRATA`**, final CPU suite `ALL_BACKEND_ZERO_R1_CPU_TESTS_PASSED` & `12/12` `clean`) | `closed` |

## 2026-12-09 独立审计补正索引

- 经 [DEC-062](../../../decisions.md#dec-062-2026-12-09-独立全链条审计纠偏与台账统一裁决) 与 [audit_reconcile_20261209_errata.md](../../../../docs/graduation/audit_reconcile_20261209_errata.md) 登记：原复核裁定保留；本轮跑于桌面 `170 W / --no-hw-lock`（非 Laptop `100 W`），且对称时移校准后 `F0` 最优交叉杆臂 ATE 为 `0.838–1.478 cm` vs `F_zero` `0.596–0.665 cm`（不引用单边 `+0.100 s` `-87.7%/-89.4%` 降幅）。
