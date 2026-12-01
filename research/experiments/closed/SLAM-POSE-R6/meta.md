# Experiment dossier: SLAM-POSE-R6

- Goal (research/goal_tree.md row): G10   Step card: D02 地图辅助旁路定位（静态多视角特征 PnP vs FAST-LIVO2 原始定位；含全部回退帧 ATE RMSE / RPE 2.0s / 更新率 / fixed40 PSNR / 资源与因果隔离）
- Architect: landing note `docs/arch/slam_pose_r6_landing.md` · close checkpoint in `docs/graduation/slam_pose_r6_review.md` (`waiver`, `--map_loc_sidecar [SLAM-POSE-R6, rejected]`)
- Status: closed_limited (ACCEPT NEGATIVE RESULT; no promotion)
- Opened / closed (UTC): 2026-12-01 / 2026-12-01
- Plan section: `plan.md` top block (`SLAM-POSE-R6`)   Snapshot on launch/before: `research/archive/plan_history/plan_history_slam_pose_r6_before_20261201.md`
- Resource class: GPU   Budget / stop rule: 单个 systemd 用户服务（d02_baseline + d02_sidecar 含 fixed40 评测）≤ 18 min（1080 s）；实测 441.436 s，6144 MiB 显存、0 泄漏、因果零回写。

## Roles and actual tools

| Role | Tool / model / session id |
|---|---|
| Planner | Antigravity (planning turn) |
| Architect | Antigravity (landing note) / Codex (`codex_ask` close checkpoint `waiver`) |
| Coder | Antigravity (execution turn) |
| Reviewer | Codex (`codex_ask` read-only review `ACCEPT NEGATIVE RESULT`) |
| Hypothesis agents | n/a (user-approved continuation) |

## Links

- Prereg: [slam_pose_r6_prereg.md](../../../../docs/graduation/slam_pose_r6_prereg.md)
- Interface (docs/arch): [slam_pose_r6_landing.md](../../../../docs/arch/slam_pose_r6_landing.md)
- Report: [slam_pose_r6_report.md](../../../../docs/graduation/slam_pose_r6_report.md)
- Review (+evidence & Architect checkpoint): [slam_pose_r6_review.md](../../../../docs/graduation/slam_pose_r6_review.md)
- Raw output (`output/…`): `output/graduation/slam_pose_r6/` (`analysis.json`, `batch.jsonl`, `preflight.json`, `d02_baseline/`, `d02_sidecar/`)

## Facts / interpretation / unknowns

- Facts (measured, with artifact): `d02_baseline` (77 train KFs, 2,909 updates = 20.78 iter/s, fixed40 PSNR 16.875 dB, 151,368 Gaussians, train/eval peak VRAM 1,757/1,337 MiB, cred P95 13.85 ms) vs `d02_sidecar` (78 train KFs, 3,130 updates = 22.36 iter/s [+7.60%], fixed40 PSNR 16.642 dB [-0.233 dB], 177,223 Gaussians, train/eval peak VRAM 1,833/1,391 MiB, cred P95 13.83 ms). Sidecar PnP accepted 0/78 (max 8 confirmed landmarks, max 3 correspondences < 16), fallback mismatch 0 (max pos diff `3.59e-7 m`), causal_violations 0 (4/78 frames had non-null landmark timestamps, all `< source_ts`), raw==refined TUM byte-identical. On 68 common timestamps matched to `D02_GT.tum`: ATE RMSE 12.670 cm vs 12.670 cm (+0.0000115%), RPE 2.0s (62 pairs) 1.3600 m / 7.4901 deg vs 1.3600 m / 7.4901 deg.
- Interpretation: Under D02 320×240 + 0.7 Hz keyframes + sparse LiDAR depth consistency + Module D `q_hat` gating, multi-view static landmark confirmation was too sparse to trigger PnP; safe fallback and zero-writeback isolation worked as designed, and `--map_loc_sidecar` is marked `rejected` (default OFF).
- Unknown / not measured: Accepted-PnP localization accuracy on D02 or Oxford (0 frames accepted here); multi-seed variance of online D02 fixed40 PSNR.

## Launch ledger (every launch incl. failed / partial)

| # | UTC | Command snapshot | Touched CUDA | Outcome |
|---|---|---|---|---|
| 1 | 2026-12-01T12:53:09Z–13:00:30Z | `systemd-run --user --unit=slam-pose-r6.service ... scripts/slam_pose_r6/run.py` (`e972ede`, `d02_baseline` + `d02_sidecar` train+eval) | Yes | `exit 0`, 441.436 s (`<= 1080 s`), 0 OOM, 0 leaks, 0/78 PnP accepted, negative result preserved |
