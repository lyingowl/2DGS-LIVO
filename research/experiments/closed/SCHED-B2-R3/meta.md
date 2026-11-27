# Experiment dossier: SCHED-B2-R3

- Goal (`research/goal_tree.md` row): `G14`   Step card: Phase 2 GPU Integration Round 1 Follow-Up 2 — complete `2×2` `(IS × AnchorSlots)` factorial matrix (`B3a`: `anc24_is_u6`) + 1-factor `u_floor=6->4` ablation (`B3b`: `anc24_is_u4`) on Oxford `360 s` under `100.0 W / 1455 MHz` + `6144 MiB` cap (`0` core SLAM edits)
- Architect: landing note [sched_b2_r2_landing.md](../../../../docs/arch/sched_b2_r2_landing.md) (reused) · close checkpoint [sched_b2_r3_checkpoint.md](../../../../docs/arch/sched_b2_r3_checkpoint.md) (`ok`)
- Status: `closed_limited` (`REV-SCHED-B2-R3` verdict: **`ACCEPT WITH ERRATA`**; `B3a` Pareto-best across 5 `three_tier` arms, `out105/all128 > B0`, `2.31%` zero-replay, mean $\Delta_{\mathrm{forget}} -1.397\text{ dB}$; `in23` `14.566` vs `B0 14.724 dB` `-0.158 dB` -> **`G14` stays open**)
- Opened / closed (UTC): 2026-11-26 / 2026-11-26
- Plan section: `plan.md` `[PHASE2-CORE]` (`#phase2-core`)   Snapshots: [before](../../../archive/plan_history/plan_history_sched_b2_r3_before_20261126.md) · [close](../../../archive/plan_history/plan_history_sched_b2_r3_close_20261126.md)
- Resource class: GPU paired ablation (`2 × <= 480 s` train + `2 × <= 180 s` NVS eval, total `<= 25 min`)   Budget / stop rule: Hard stop on inactive hw lock, `b1_leak_watchdog > 0`, VRAM `> 4.5 GB`/OOM, or `> 15%` median `iter/s` drop vs `b0_r2`

## Roles and actual tools

| Role | Tool / model / session id |
|---|---|
| Planner / Coordinator | AGY Planning & Execution (`5dc790b1-baf8-455a-8473-aad96a2d7504`) |
| Runner / Author | AGY Execution Turn (`5dc790b1-baf8-455a-8473-aad96a2d7504`, `0` core SLAM edits) |
| Reviewer | Independent read-only `research` subagent (`REV-SCHED-B2-R3`, `b85c1ed8-97dc-47ec-9616-3b80281f1b72`) |

## Links

- Prereg: [sched_b2_r3_prereg.md](../../../../docs/graduation/sched_b2_r3_prereg.md)
- Checkpoint: [sched_b2_r3_checkpoint.md](../../../../docs/arch/sched_b2_r3_checkpoint.md)
- Upstream Reports: [sched_b2_report.md](../../../../docs/graduation/sched_b2_report.md) · [sched_b2_r2_report.md](../../../../docs/graduation/sched_b2_r2_report.md)
- Report: [sched_b2_r3_report.md](../../../../docs/graduation/sched_b2_r3_report.md)
- Review: [sched_b2_r3_review.md](../../../../docs/graduation/sched_b2_r3_review.md) (`ACCEPT WITH ERRATA`)
- Raw output (`output/…`): `output/graduation/sched_b2_r3/{b3a,b3b}/`

## Facts / interpretation / unknowns

- **Facts (independently verified by `REV-SCHED-B2-R3`)**:
  - `code_metrics.py`: `0` core SLAM edits (`train_slam.py=7345, training()=3100, flags=242, scene/__init__.py=2201`), `sched_b2_test.py` `6/6` PASS, `build_sched_b2_workcopy.py --check` consistent.
  - Under `external_hw_lock` (`100.0 W / 1455.0 MHz`) + `6144 MiB` cap (`0` leaks, `0` OOM, `0` post-replay offline training, `torch_cuda_peaks_mib` persisted):
    - `B3a (anc24_is_u6)`: `7,390` iters (`7,365` eff), zero-replay `2.31% (5/216)`, `min_updates=6`, `min_uid=13` (`E/M/L=10/5/17`), `in23=14.566 dB` (med `16.261`, SSIM `0.5742`), `out105=12.566 dB` (med `12.236`, beats `B0`), `all128=12.925 dB` (med `13.023`, beats `B0`), $\Delta_{\mathrm{forget}}$ mean `-1.397 dB` / med `-0.948` / P90 `+2.920` / sev `18.5%`, med `15.70 iter/s` (`-3.68%`), VRAM peak `4263.0 MiB` (`torch` `1399.4/3530.0 MiB`).
    - `B3b (anc24_is_u4)`: `7,380` iters (`7,355` eff, `gradient_roster.json closed=True`), zero-replay `2.31%`, `min_updates=4`, `in23=14.509 dB`, `out105=12.371 dB`, `all128=12.755 dB`, $\Delta_{\mathrm{forget}}$ mean `-1.292 dB` / med `-0.999` / P90 `+3.176`, med `15.00 iter/s`, VRAM peak `4484.0 MiB` (`torch` `1406.0/3586.0 MiB`).
- **Interpretation**: `B3a` confirms positive synergy between `anchor_slots=24` and clipped IS weighting (`out105 +0.325 dB`, `all128 +0.274 dB`, $\Delta_{\mathrm{forget}} -0.100\text{ dB` vs `B2b`), and `B3a` strictly dominates `B3b` (`u_floor=6 > 4`). Remaining `-0.158 dB` `in23` gap below `B0` establishes the pure-scheduling ceiling prior to `CRED-D2` + `DENS-G2`.
- **Unknown / not measured**: Multi-module (`D + B + G`), 3-seed variance (`G8`), Stage 1 TLS geometry, and M3DGR `D01` Stage 2 remain `not_measured`.

## Launch ledger

| # | UTC | Command snapshot | Touched CUDA | Outcome |
|---|---|---|---|---|
| 1 | 2026-11-26T12:11Z | `build_sched_b2_workcopy.py --check` + `prepare_sched_b2.py --arm {b3a,b3b}` + `--write-argv-only` | no (`0 GPU`) | PASS |
| 2 | 2026-11-26T12:12Z | `train_sched_b2.sh --arm b3a` + `eval_sched_b2.py --arm b3a` | yes (`469.05s + 29.74s`) | PASS `exit 0`, `0` leaks, `in23=14.566`, `out105=12.566`, `all128=12.925` (E1 `:cloud:10432`) |
| 3 | 2026-11-26T12:21Z | `train_sched_b2.sh --arm b3b` + `eval_sched_b2.py --arm b3b` | yes (`468.23s + 26.97s`) | PASS `exit 0`, `0` leaks, `closed=True`, `in23=14.509`, `u_floor=4` inferior to `6` |
