# Experiment dossier: DIAG-CEILING-R1

- Goal (`research/goal_tree.md` row): `G10 / G14 / G15 / G16`   Step card: D02 根因透彻分解与当前 `320×240` 下游管线天花板实证（0 核源码改动：`SEED-D02-R1` 纯 CPU 归因 + `d02_dg_ssim_s1` 关 B 开 SSIM 掩膜 + `d02_plateau_s1` 10k/15k 离线收敛平台测试）
- Architect: 0 core SLAM edits (`train_slam.py`, `scene/__init__.py`, `scene/gaussian_model.py`, `ros_bridge.py`, `replay_bridge.py` untouched)
- Status: planned
- Opened / closed (UTC): 2026-12-02 / pending
- Plan section: `plan.md` top block (`DIAG-CEILING-R1`)   Snapshot before: `research/archive/plan_history/plan_history_diag_ceiling_r1_before_20261202.md`
- Resource class: CPU + GPU   Budget / stop rule: 单个 `systemd --user` 服务总预算 ≤ 16 min（960 s），`100 W / 1455 MHz`，`6144 MiB` cap，0 泄漏，`plateau.py` 0 步渲染一致性误差 ≤ 0.05 dB。

## Roles and actual tools

| Role | Tool / model / session id |
|---|---|
| Planner | Antigravity (planning turn) |
| Coder | Antigravity (execution turn) |
| Reviewer / Architect checkpoint | Codex (`codex_ask`, read-only, pending) |

## Links

- Prereg: [diag_ceiling_r1_prereg.md](../../../../docs/graduation/diag_ceiling_r1_prereg.md)
- Report: pending
- Review (+evidence): pending
- Raw output (`output/…`): `output/graduation/diag_ceiling_r1/` (pending)

## Launch ledger (every launch incl. failed / partial)

| # | UTC | Command snapshot | Touched CUDA | Outcome |
|---|---|---|---|---|
| 1 | 2026-12-02 08:35 | `systemd-run --user --wait --unit=diag-ceiling-r1 ... run.py` (`43d1cc5`) | yes (`d02_dg_ssim_s1`, 0 optimizer steps) | `exit 1`, `34.259 s` (`33.443 s` arm wall); `RuntimeError: recv clock preflight failed: frame 0 recv_age_sec=4.157123804092407 outside [0, 4.000]` (4.087 s cold D/G bootstrap before frame-0 check). Preserved as `d02_dg_ssim_s1_attempt1_cold_cuda_4p16s`. |
| 2 | 2026-12-02 08:46 | `systemd-run --user --wait --unit=diag-ceiling-r1 ... run.py` (`3c23908`) | yes (`d02_dg_ssim_s1` completed; `d02_plateau_s1` 0 optimizer steps) | `exit 1`, `15m 48.5 s` (`TimeoutError: batch deadline reached` at `944 s`). Stage 1 `d02_dg_ssim_s1` completed cleanly (`0` leaks, `fixed40 PSNR = 16.315 dB`, `outside_box = 17.580 dB`, `51` keyframes after a 34 s early stall at iter 0→1); Stage 2 `plateau.py` timed out before GPU optimization inside pure-Python `pc2.read_points` decoding `/cloud_registered`. Preserved as `d02_plateau_s1_attempt2_timeout` and `plateau_attempt2.log`. |
