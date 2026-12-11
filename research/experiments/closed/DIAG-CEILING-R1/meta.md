# Experiment dossier: DIAG-CEILING-R1

- Goal (`research/goal_tree.md` row): `G10 / G14 / G15 / G16`   Step card: D02 根因透彻分解与当前 `320×240` 下游管线天花板实证（0 核源码改动：`SEED-D02-R1` 纯 CPU 归因 + `d02_dg_ssim_s1` 关 B 开 SSIM 掩膜 + `d02_plateau_s1` 10k/15k 离线收敛平台测试）
- Architect: `0` core SLAM edits (`train_slam.py=7544`, `training()=3059`, `flags=278`); Codex Architect close sign-off (`PASS`, pivot to 5-min frontend localization diagnostic approved)
- Status: closed (`PASS WITH ERRATA — PIVOT RULE MET`)
- Opened / closed (UTC): 2026-12-02 / 2026-12-02
- Plan section: `plan.md` top block (`DIAG-CEILING-R1`)   Snapshot before: `research/archive/plan_history/plan_history_diag_ceiling_r1_before_20261202.md`
- Resource class: CPU + GPU   Budget / stop rule: 单个 `systemd --user` 服务总预算 ≤ 16 min（960 s），`100 W / 1455 MHz`（Stage 1），`6144 MiB` cap，0 泄漏，`plateau.py` 0 步渲染一致性误差 ≤ 0.05 dB（实测 `4.77e-5 dB`）。Stage 2 离线续训采用 `--no-hw-lock`（非在线耗时对比口径）。

## Roles and actual tools

| Role | Tool / model / session id |
|---|---|
| Planner | Antigravity (planning turn) |
| Coder | Antigravity (execution turn) |
| Reviewer / Architect checkpoint | Codex (`codex_ask`, read-only, `PASS WITH ERRATA`, 0 core SLAM edits) |

## Links

- Prereg: [diag_ceiling_r1_prereg.md](../../../../docs/graduation/diag_ceiling_r1_prereg.md)
- Report: [diag_ceiling_r1_report.md](../../../../docs/graduation/diag_ceiling_r1_report.md)
- Review (+evidence): [diag_ceiling_r1_review.md](../../../../docs/graduation/diag_ceiling_r1_review.md)
- Raw output (`output/…`): `output/graduation/diag_ceiling_r1/` (`cpu_audit.json`, `analysis.json`, `d02_dg_ssim_s1/`, `d02_plateau_s1/`, plus preserved Attempt #1/#2 artifacts)

## Launch ledger (every launch incl. failed / partial)

| # | UTC | Command snapshot | Touched CUDA | Outcome |
|---|---|---|---|---|
| 1 | 2026-12-02 08:35 | `systemd-run --user --wait --unit=diag-ceiling-r1 ... run.py` (`43d1cc5`) | yes (`d02_dg_ssim_s1`, 0 optimizer steps) | `exit 1`, `34.259 s` (`33.443 s` arm wall); `RuntimeError: recv clock preflight failed: frame 0 recv_age_sec=4.157123804092407 outside [0, 4.000]` (4.087 s cold D/G bootstrap before frame-0 check). Preserved as `d02_dg_ssim_s1_attempt1_cold_cuda_4p16s`. |
| 2 | 2026-12-02 08:46 | `systemd-run --user --wait --unit=diag-ceiling-r1 ... run.py` (`3c23908`) | yes (`d02_dg_ssim_s1` completed; `d02_plateau_s1` 0 optimizer steps) | `exit 1`, `15m 48.5 s` (`TimeoutError: batch deadline reached` at `944 s`). Stage 1 `d02_dg_ssim_s1` completed cleanly (`0` leaks, `fixed40 PSNR = 16.315 dB`, `outside_box = 17.580 dB`, `51` keyframes after a 34 s early stall at iter 0→1); Stage 2 `plateau.py` timed out before GPU optimization inside pure-Python `pc2.read_points` decoding `/cloud_registered`. Preserved as `d02_plateau_s1_attempt2_timeout` and `plateau_attempt2.log`. |
| 3 | 2026-12-02 11:03 | `systemd-run --user --wait --unit=diag-ceiling-plateau ... plateau.py --arm-dir output/graduation/seed_d02_r1/d02_b0_s1` (`e6645e3`) | yes (`d02_b0_s1` continuation `3898 -> 15000`) | `exit 0`, `5m 1.788 s` (`193.568 s` optimization loop; `peak_vram = 1510 MiB`, `--no-hw-lock` for offline fixed-view ceiling check). `0` leaks (`82` train KFs); 0-step parity `mean=4.77e-5 dB`; `fixed40 PSNR` `16.935 -> 17.431 (10k) -> 17.534 (15k) dB`, `outside_box` `18.226 -> 18.681 -> 18.760 dB` (`+0.079 dB` for `10k->15k`, `+0.599 dB` total vs `B0`). Pivot rule met (`< 0.30 dB` and `<= 2.50 dB`). |

## 2026-12-09 独立审计补正索引

- 经 [DEC-062](../../../decisions.md#dec-062-2026-12-09-独立全链条审计纠偏与台账统一裁决) 与 [audit_reconcile_20261209_errata.md](../../../../docs/graduation/audit_reconcile_20261209_errata.md) 登记：原历史裁定文本保留；Attempt #3 实测偏离预注册 `D+G+SSIM` 臂改用 `d02_b0_s1` 无权重 `B0`（累计耗时 `~1,285 s > 960 s`），仅作固定 `224,706` surfels 下界诊断，不代表开放拓扑 2DGS 或 `D+G+SSIM` 天花板。
