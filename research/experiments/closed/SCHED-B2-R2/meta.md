# Experiment dossier: SCHED-B2-R2

- Goal (`research/goal_tree.md` row): `G14`   Step card: Phase 2 GPU Integration Round 1 Follow-Up — 1-factor ablation isolating IS loss weighting (`B2a`: `three_tier_no_is`) and dual-subpool spatial anchor reserve (`B2b`: `anchor24_rot8_no_is`, `anchor_slots=24` / `rot=8` inside `capacity=32`) on Oxford `360 s` under `100.0 W / 1455 MHz` + `6144 MiB` cap
- Architect: landing note [sched_b2_r2_landing.md](../../../../docs/arch/sched_b2_r2_landing.md) · close checkpoint [sched_b2_r2_checkpoint.md](../../../../docs/arch/sched_b2_r2_checkpoint.md) (`ok`)
- Status: `closed_limited` (`REV-SCHED-B2-R2` verdict: **`ACCEPT WITH ERRATA`**; mechanism, `1.85%` zero-replay, `min_uid=13`, P90 forgetting `+2.445 dB`, E1/E3 fixes PASSED; prereg `in23 >= B0` NOT MET -> **`G14` stays open**)
- Opened / closed (UTC): 2026-11-26 / 2026-11-26
- Plan section: `plan.md` `[PHASE2-CORE]` (`#phase2-core`)   Snapshots: [before](../../../archive/plan_history/plan_history_sched_b2_r2_before_20261126.md) · [close](../../../archive/plan_history/plan_history_sched_b2_r2_close_20261126.md)
- Resource class: CPU parity pre-gate (`<= 5 min`) + GPU paired ablation (`2 × <= 480 s` train + `2 × <= 180 s` NVS eval, total `<= 25 min`)   Budget / stop rule: Hard stop on missing hw lock, `b1_leak_watchdog > 0`, VRAM `> 4.5 GB`/OOM, `> 15%` median `iter/s` drop vs `b0_r2`, or CPU parity failure

## Roles and actual tools

| Role | Tool / model / session id |
|---|---|
| Planner / Coordinator | AGY Planning & Execution (`5dc790b1-baf8-455a-8473-aad96a2d7504`) |
| Architect / Coder | AGY Execution Turn (`5dc790b1-baf8-455a-8473-aad96a2d7504`) |
| Reviewer | Independent read-only `research` subagent (`REV-SCHED-B2-R2`, `53649adc-e57a-4ae9-b574-246a36e5b05a`) |

## Links

- Prereg: [sched_b2_r2_prereg.md](../../../../docs/graduation/sched_b2_r2_prereg.md)
- Interface (`docs/arch`): [sched_b2_r2_landing.md](../../../../docs/arch/sched_b2_r2_landing.md) · [sched_b2_r2_checkpoint.md](../../../../docs/arch/sched_b2_r2_checkpoint.md)
- Upstream Stage 1 Pilot: [sched_b2_report.md](../../../../docs/graduation/sched_b2_report.md) · [sched_b2_review.md](../../../../docs/graduation/sched_b2_review.md)
- Report: [sched_b2_r2_report.md](../../../../docs/graduation/sched_b2_r2_report.md)
- Review: [sched_b2_r2_review.md](../../../../docs/graduation/sched_b2_r2_review.md) (`ACCEPT WITH ERRATA`)
- Raw output (`output/…`): `output/graduation/sched_b2_r2/{b2a_attempt1_emu_bug,b2a,b2b}/`

## Facts / interpretation / unknowns

- **Facts (independently verified by `REV-SCHED-B2-R2`)**:
  - `code_metrics.py`: `train_slam.py=7345 <= 7359`, `training()=3100 <= 3109`, `flags=242` (`--sched_b2_anchor_slots` `[SCHED-B2-R2, experimental]` default `0`), `scene/__init__.py=2201` (`0` delta), `utils/sched_budget.py` AST max `85 <= 150`, `utils/sched_slam_adapter.py` max `69 <= 150`, `utils/gpu_laptop_emu.py` max `61 <= 150`, `test_sched_b1.py` `7/7` PASS, `scripts/sched_b2_test.py` `6/6` PASS.
  - Under `external_hw_lock` (`100.0 W / 1455.0 MHz`) + `6144 MiB` cap (`0` leaks, `0` OOM, `0` post-replay offline training, `torch_cuda_peaks_mib` persisted):
    - `B2a (three_tier_no_is, anchor_slots=0)`: `7,842` iters (`7,815` eff), zero-replay `3.24% (7/216)`, `min_uid=34` (`E/M/L=1/6/25`), `in23=14.413 dB`, `out105=12.397 dB` (`-0.237 dB` vs `B1`), `all128=12.759 dB`, $\Delta_{\mathrm{forget}}$ mean `-1.235 dB` / P90 `+2.977 dB`, med `16.30 iter/s`, VRAM peak `4240.0 MiB` (`torch` `1455.7/3450.0 MiB`).
    - `B2b (anchor24_rot8_no_is, anchor_slots=24)`: `7,494` iters (`7,469` eff), zero-replay **`1.85% (4/216)`**, `min_uid=13` (`E/M/L=10/5/17`), post-`4800` early replays `267` (vs `178` in `B2a`), `in23=14.522 dB` (med `16.010`, SSIM `0.5734`), `out105=12.241 dB`, `all128=12.651 dB`, $\Delta_{\mathrm{forget}}$ mean `-1.297 dB` / P90 **`+2.445 dB`** / severe `16.2%`, med `15.20 iter/s` (`-6.75%` vs `B0`), VRAM peak `4294.0 MiB` (`torch` `1390.7/3484.0 MiB`).
- **Interpretation**: IS OFF alone did not recover `in23` and hurt `out105`; dual-subpool `anchor_slots=24` restored early anchors and achieved best-in-class zero-replay (`1.85%`) and forgetting tail (`P90 +2.445 dB`), yet `in23` (`-0.202 dB`) & `out105` (`-0.278 dB`) stayed below `B0`.
- **Unknown / not measured**: Combined `anchor_slots=24 + IS ON` (`u_floor` tuned), 3-seed variance (`G8`), Stage 1 TLS geometry, and M3DGR `D01` Stage 2 remain `not_measured`.

## Launch ledger

| # | UTC | Command snapshot | Touched CUDA | Outcome |
|---|---|---|---|---|
| 1 | 2026-11-26T10:44Z | `test_sched_b1.py` + `sched_b2_test.py` + `prepare_sched_b2.py --arm {b2a,b2b}` | no (`0 GPU`) | PASS (`7/7`, `6/6`) |
| 2 | 2026-11-26T10:45Z | `train_sched_b2.sh --arm b2a --run-id 20261126T_sched_b2_r2_b2a` | no (`0.15s`) | FAILED `exit 1` (`gpu_laptop_emu` `__enter__` indentation bug; preserved in `b2a_attempt1_emu_bug/`) |
| 3 | 2026-11-26T10:47Z | `train_sched_b2.sh --arm b2a --run-id 20261126T_sched_b2_r2_b2a_r2` + `eval_sched_b2.py` | yes (`473.45s + 23.58s`) | PASS `exit 0`, `0` leaks, `in23=14.413 dB` (E2-R2 `:cloud:10437`) |
| 4 | 2026-11-26T10:56Z | `train_sched_b2.sh --arm b2b --run-id 20261126T_sched_b2_r2_b2b` + `eval_sched_b2.py` | yes (`470.60s + 30.07s`) | PASS `exit 0`, `0` leaks, `in23=14.522 dB`, zero-replay `1.85%` (E2-R2 `:cloud:10432`) |
