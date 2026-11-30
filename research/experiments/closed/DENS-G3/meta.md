# Experiment dossier: DENS-G3

- Goal (`research/goal_tree.md` row): `G16` (Module G / Innovation III, Priority #3) & `G17` (`bg_r2`/`bdg_r2` Freeze Gate F1)   Step card: Phase A Task `A0` (`b0_r2_measured` depth-only export + 360 s TLS backfill) + `DENS-G3` — recover Oxford DEC-014 `in23` NVS while retaining equal-budget 360 s TLS geometry gains via gradient-gated splitting (`split_require_grad_ratio=0.5`) and relaxed background scale bounds (`e_tol_m=0.035, r_max_m=0.50`)
- Architect: landing note [dens_g3_landing.md](../../../../docs/arch/dens_g3_landing.md) · close checkpoint [dens_g3_checkpoint.md](../../../../docs/arch/dens_g3_checkpoint.md) (verdict **`ok`**: `train_slam.py=7474 [-29 net]`, `training()=3072 [0 delta]`, `flags=256` w/ 2 legacy-default `[DENS-G3, experimental]` flags `--dens_g2_r_max_m=0.20` & `--dens_g2_split_grad_ratio=0.0`, `scene/gaussian_model.py=1515 / _merge=158 [0 delta]`, `dens_adaptive=72`, `dens_slam_adapter=85 <= 150`, frozen repos `0` delta)
- Status: **`closed_limited` (`ACCEPT WITH ERRATA` by independent `REV-DENS-G3` | Freeze Gate F1: `CONDITIONAL PASS — FREEZE FOR STAGE 2 WITH COUPLING CAVEAT`, [DEC-056](../../../decisions.md#dec-056-phase-a-a0--cred-d3--dens-g3--freeze-gate-f1结案与-stage-2-放行))** — Task `A0` closed `b0_r2_measured` TLS (`REV-DENS-G2` `G-E1` CLOSED), `bg_r2` strictly Pareto-dominated `bg` on every NVS/TLS/forgetting/speed metric (`all128 +0.516 dB`, TLS `acc -10.41%` / `chamfer -8.25%` vs `B3a`, exact cap `593,098`), and `bdg_r2` restored zero-waiver compliance (`P95=17.41 ms`, `ledger_closed=True`, `all128 +0.623 dB` vs `bdg`, TLS `acc -15.02%`); partial `in23` (`-0.217/-0.367 dB` vs `-0.10 dB`) / Chamfer miss & `not_measured` Stage 2 D01 ghosting keep **`G16` & `G17` open** under Freeze conditions `(C1)` & `(C2)`
- Opened / closed (UTC): 2026-11-27 / 2026-11-27
- Plan section: `plan.md` `[PHASE2-CORE]` (`#phase2-core`)   Snapshots: [before](../../../archive/plan_history/plan_history_phase_a_before_20261126.md) · [close](../../../archive/plan_history/plan_history_phase_a_close_20261126.md)
- Resource class: Task `A0` depth-only CUDA export + pure-CPU TLS + Pure-CPU sweep (`42.62 s`, `8/8` PASS) + serialized Laptop-emulated 6 GB GPU Phase A runs (`bg_r2`, `bdg_r2`, `100.0 W / 1455 MHz` + `6144 MiB`) + pure-CPU 360 s TLS eval (`CUDA_VISIBLE_DEVICES=""`)   Budget / stop rule: Hard stop on `b1_leak_watchdog > 0`, VRAM `> 4.5 GB`/OOM, `> 15%` median `iter/s` drop, `cred_p95_ms > 20.0 ms`, or `N_term > 593,098` — all passed (`0` hard stops/waivers; optional `g1_r2` omitted per `#83`)

## Roles and actual tools (record substitutions/absences truthfully)

| Role | Tool / model / session id |
|---|---|
| Planner | Swarm Coordinator (dispatched `A0` `#74`, `DENS-G3` `#76`, Phase A GPU `#83`, `DEC-056` closure `#97`) |
| Architect & Adapter | Swarm worker `@dens-g2-prep` (`dens_g3_landing.md`, `dens_g3_prereg.md`, `utils/dens_adaptive.py`, `utils/dens_slam_adapter.py`, `scripts/dens_g2_test.py`, `dens_g3_report.md`, `dens_g3_checkpoint.md`) |
| Core Wiring & GPU Execution | Swarm worker `@sched-b2` (Task `A0` `b0_r2_depth_export` + `b0_r2_measured` TLS, `train_slam.py` 2 flags, `phase2_dbg` workcopy, serialized GPU `bg_r2` & `bdg_r2` runs + NVS/forgetting eval) |
| Post-GPU TLS & Closure | Swarm worker `@gpu-emu` (pure-CPU 360 s TLS eval `tls_360s_phase_a_summary.json` & `DEC-056` ledger sync) |
| Reviewer | Independent read-only Swarm Reviewer `@verifier` (Pre-GPU Gate `#82` PASS + formal `REV-DENS-G3` in `docs/graduation/dens_g3_review.md` `ACCEPT WITH ERRATA` | Freeze Gate F1: `CONDITIONAL PASS — FREEZE FOR STAGE 2 WITH COUPLING CAVEAT`) |

## Links

- Prereg: [dens_g3_prereg.md](../../../../docs/graduation/dens_g3_prereg.md)
- Interface & checkpoints (`docs/arch`): [dens_g3_landing.md](../../../../docs/arch/dens_g3_landing.md) · [dens_g3_checkpoint.md](../../../../docs/arch/dens_g3_checkpoint.md) · [laptop_gpu_emulation.md](../../../../docs/arch/laptop_gpu_emulation.md)
- Implementation & Tests: [dens_adaptive.py](../../../../utils/dens_adaptive.py) · [dens_slam_adapter.py](../../../../utils/dens_slam_adapter.py) · [dens_g2_test.py](../../../../scripts/dens_g2_test.py)
- Report: [dens_g3_report.md](../../../../docs/graduation/dens_g3_report.md)
- Independent Review (`REV-DENS-G3`): [dens_g3_review.md](../../../../docs/graduation/dens_g3_review.md) (`ACCEPT WITH ERRATA` | Freeze Gate F1: `CONDITIONAL PASS`)
- Plan snapshots: [before](../../../archive/plan_history/plan_history_phase_a_before_20261126.md) · [close](../../../archive/plan_history/plan_history_phase_a_close_20261126.md)
- Decision entry: [DEC-056](../../../decisions.md#dec-056-phase-a-a0--cred-d3--dens-g3--freeze-gate-f1结案与-stage-2-放行)
- Raw output (`output/…`): `output/graduation/phase2_dbg/b0_r2_depth_export/`, `output/graduation/phase2_dbg/tls_eval/b0_r2_measured/`, `output/graduation/phase2_dbg/{bg_r2,bdg_r2}/`, `output/graduation/phase2_dbg/tls_eval/tls_360s_phase_a_summary.json`

## Facts / interpretation / unknowns

- **Facts (independently verified in `REV-DENS-G3`)**:
  - **Task `A0` `b0_r2_measured` TLS backfill**: bit-exact parity (`in23=14.723990 dB`, `248/248` NPZs, zero training steps) -> 360 s TLS `acc=0.3577 m` (med `0.0714` / P95 `2.2601`), `comp=0.7859 m`, `chamfer=0.5718 m`, `F1@0.05=0.2869`, `F1@0.10=0.5401` (`gradient_roster.json` closed). Direct paired `g1` vs `b0_r2_measured`: `acc -8.24%`, `F1@0.10 +0.0079` (`0.5480`), `comp +4.44%`, `chamfer +0.48%` (`REV-DENS-G2` `G-E1` CLOSED).
  - **Code health & pure-CPU sweep**: `train_slam.py=7474` (`-29` net), `training()=3072` (`0` delta), `flags=256` (`--dens_g2_r_max_m=0.20`, `--dens_g2_split_grad_ratio=0.0` tagged `[DENS-G3, experimental]`), `scene/gaussian_model.py=1515 / _merge=158` (`0` delta), `dens_adaptive=72` / `dens_slam_adapter=85 <= 150`; `8/8` `dens_g2_test.py` (`4` hooks `P95 <= 7.82–7.99 ms <= 15.0 ms`) + `7/7` `dens_g1_test.py` PASS. Locked `(e_tol_m=0.035, r_max_m=0.50, split_require_grad_ratio=0.5)` raised Oxford Q1/All area retention `78.21/53.05% -> 100.0/75.54%`, held `k16 e>0.05m = 0.000%`, and cut offline splits `-78.74%`.
  - **GPU `bg_r2` (`B3a + DENS-G3 uniform`, exact cap `N_term=593,098`, `0` hard stops/leaks/OOM)**: strictly **Pareto-dominated `bg`** — `in23 14.349` (`+0.175 dB` vs `bg 14.174`), `out105 12.261` (`+0.591 dB`), `all128 12.636` (`+0.516 dB`), beats `B3a` on `all128 SSIM 0.5771` & `LPIPS 0.5363`, lowest `torch_reserved=3,278 MiB` (`nvsmi 4338 MiB`), `15.40 iter/s` (`-1.91%`), $\Delta_{\mathrm{forget}}$ P90 `+2.239 dB`, zero-replay `2.31%`, online splits `-25.95%` (`749k -> 555k`), AND 360 s TLS **`acc=0.3732 m (-10.41% vs B3a)`**, **`comp=0.8119 m (-7.23% vs B3a, -9.64% vs bg)`**, **`chamfer=0.5926 m (-8.25% vs B3a, -5.75% vs bg)`**, `F1@0.10=0.4487` (`+0.0043`).
  - **GPU `bdg_r2` (`B3a + CRED-D3 + DENS-G3`, `ledger_closed=True`, `0` hard stops/waivers)**: `in23 14.199` (`+0.341 dB` vs `bdg`), `out105 12.018` (`+0.684 dB`), `all128 12.410` (`+0.623 dB`), `CRED-D3 P95=17.41 ms <= 20.0 ms`, `15.60 iter/s` (`-0.64%`), `N_term=552,935 <= 593,098` (`-6.77%` due to Oxford sparse-stride `q_mean=0.4449/0.4561`), $\Delta_{\mathrm{forget}}$ P90 `+1.901 dB`, 360 s TLS **`acc=0.3540 m (-15.02% vs B3a)`**, `chamfer=0.6233 m` (`-3.49%`), `F1@0.10=0.4561` (`+0.0117`).
  - **5 Disclosed Errata (`REV-DENS-G3`)**: `G3-E1` (`bg_r2` pre-existing `GS-A5` non-RGB `:cloud:10432` drain `ledger_closed=False`, `248/248` RGB clean); `G3-E2` (`in23 -0.217/-0.367 dB` vs `-0.10 dB` prereg bar; Chamfer `-8.25%/-3.49%` partial vs `-10%`); `G3-E3` (`q_mean` `n=243` `0.4449` vs `n=248` `0.4561` denominator); `G3-E4` (wrapper `471/473 s` vs `guard_status.json` `468.63/469.61 s`); `G3-E5` (`g1_r2` omitted; Stage 2 D01 ghosting `not_measured`).
- **Interpretation**: `DENS-G3` (`0.035/0.50/0.5`) passes Freeze Gate F1 conditionally (**`CONDITIONAL PASS — FREEZE FOR STAGE 2 WITH COUPLING CAVEAT`**) under conditions `(C1)` honest Oxford trade-off disclosure and `(C2)` verify `q_mean` vs `tau_static_densify=0.65` and `N_term` cap utilization under Stage 2 `15–30 Hz` stride without silent retuning.
- **Unknown / not measured**: Optional `g1_r2` (`not_run`); **Stage 2 M3DGR D01 post-occlusion ghosting `-30%` target** (`not_measured`, `/media/zcyf/新加卷` unmounted / `Dynamic01.bag` absent); 3-seed variance (`G8`, `not_measured`); **`G16` & `G17` stay `open`**.

## Launch ledger (every launch incl. failed / partial; missing log = unknown)

| # | UTC | Command snapshot | Touched CUDA | Outcome |
|---|---|---|---|---|
| 1 | 2026-11-26T23:16Z | Task `A0`: `oxford_eval_run.py` depth-only export on `b0_r2/terminal_checkpoint` + pure-CPU `oxford_eval_geometry.py` (`b0_r2_measured`) | yes (eval only) | **PASS** — bit-exact `in23=14.723990 dB`, `248/248` NPZs, TLS `acc 0.3577 / comp 0.7859 / chamfer 0.5718 / F1@0.10 0.5401` |
| 2 | 2026-11-27T07:18Z | Pure-CPU `dens_g2_test.py` (`8/8`) + `dens_g1_test.py` (`7/7`) + 3-config Oxford/D01 sweep (`42.62 s`) | no (`0 GPU`) | **PASS** — locked `(0.035, 0.50, 0.5)` (`4` hooks `P95 <= 7.82–7.99 ms <= 15.0 ms`; Pre-GPU Gate `#82` PASS) |
| 3 | 2026-11-26T23:54Z | `train_phase2_dbg.sh --arm bg_r2` + `eval_sched_b2.py` (`output/graduation/phase2_dbg/bg_r2/`) | yes (`100W/1455MHz/6GB`) | **PASS (`rc=0`, `468.63 s`)** — exact cap `N_term=593,098`, `0` hard stops/leaks/OOM, `all128 12.636 (+0.516 vs bg)`, `torch_res 3278 MiB` |
| 4 | 2026-11-27T00:04Z | `train_phase2_dbg.sh --arm bdg_r2` + `eval_sched_b2.py` (`output/graduation/phase2_dbg/bdg_r2/`) | yes (`100W/1455MHz/6GB`) | **PASS (`rc=0`, `469.61 s`)** — `ledger_closed=True`, `0` hard stops/waivers, `N_term=552,935`, `all128 12.410 (+0.623 vs bdg)` |
| 5 | 2026-11-27T00:18Z | `CUDA_VISIBLE_DEVICES="" oxford_eval_geometry.py` (`bg_r2` `131.6 s` & `bdg_r2` `121.2 s`) | no (`0 GPU`) | **PASS** — `bg_r2` `acc 0.3732 (-10.41%) / chamfer 0.5926 (-8.25% vs B3a, -5.75% vs bg)`; `bdg_r2` `acc 0.3540 (-15.02%) / chamfer 0.6233 (-3.49%)` |
