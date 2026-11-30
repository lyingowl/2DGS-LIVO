# Experiment dossier: CRED-D3

- Goal (`research/goal_tree.md` row): `G15` (Module D / Innovation I, Priority #2) & `G17` (`bdg_r2` 3-module Freeze Gate F1)   Step card: Phase A Freeze Gate F1 — add half-resolution DIS optical flow (`fast_dis = dis_ultrafast@0.5`) to cut idle CPU P95 `<= 10.0 ms` (live-SLAM `P95 <= 20.0 ms`, `0` waivers), recover Oxford static `in23` PSNR (`>= B3a - 0.10 dB`) via `--cred_d2_soft_floor 0.25`, and upgrade `cred_d2_log.csv` to 10-column per-keyframe rows (closing `REV-CRED-D2` errata `D-E1..D-E3`)
- Architect: landing note [cred_d3_landing.md](../../../../docs/arch/cred_d3_landing.md) · close checkpoint [cred_d3_checkpoint.md](../../../../docs/arch/cred_d3_checkpoint.md) (verdict **`ok`**: `train_slam.py=7474 [-29 net]`, `training()=3072 [0 delta]`, `0` new `CRED-D3` flags, `ros_bridge=1325 [0]`, `scene/__init__=2210 [0]`, `cred_dynamic=104`, `cred_slam_adapter=123 <= 150`, frozen TB-1 `0` delta)
- Status: **`closed_limited` (`ACCEPT WITH ERRATA` by independent `REV-CRED-D3` | Freeze Gate F1: `PASS — FREEZE`, [DEC-056](../../../decisions.md#dec-056-phase-a-a0--cred-d3--dens-g3--freeze-gate-f1结案与-stage-2-放行))** — `D-E1..D-E3` ALL CLOSED (`bd_r2 P95=16.15 ms`, `bdg_r2 P95=17.41 ms <= 20.0 ms`, `0` waivers, `248` CSV rows, `bd_r2` beats `B3a` on ALL NVS splits `in23 14.583 / out105 12.593 / all128 12.950`, `+7.0%` `iter/s`, `ledger_closed=True`, TLS `F1@0.10 0.4701`); **`G15` & `G17` remain `open`** pending Stage 2 M3DGR D01/D02 & Track B unseen-category evaluation
- Opened / closed (UTC): 2026-11-27 / 2026-11-27
- Plan section: `plan.md` `[PHASE2-CORE]` (`#phase2-core`)   Snapshots: [before](../../../archive/plan_history/plan_history_phase_a_before_20261126.md) · [close](../../../archive/plan_history/plan_history_phase_a_close_20261126.md)
- Resource class: Pure-CPU D02 sweep & unit gate (`7/7` PASS, `0` GPU) + serialized Laptop-emulated 6 GB GPU Phase A runs (`bd_r2`, `bdg_r2`, `100.0 W / 1455 MHz` + `6144 MiB`) + pure-CPU 360 s TLS eval (`CUDA_VISIBLE_DEVICES=""`)   Budget / stop rule: Hard stop on `b1_leak_watchdog > 0`, VRAM `> 4.5 GB`/OOM, live-SLAM `cred_p95_ms > 20.0 ms` (NO waivers), or `> 15%` median `iter/s` drop vs `B3a` — all passed (`0` hard stops/waivers; cold-start `bd_r2_attempt1_rc124` preserved untouched)

## Roles and actual tools (record substitutions/absences truthfully)

| Role | Tool / model / session id |
|---|---|
| Planner | Swarm Coordinator (dispatched Phase A `CRED-D3` as `#75`, `DEC-056` closure `#97`) |
| Architect & Adapter | Swarm worker `@cred-d2-prep` (`cred_d3_landing.md`, `cred_d3_prereg.md`, `utils/cred_dynamic.py`, `utils/cred_slam_adapter.py`, `scripts/cred_d2_test.py`, `cred_d3_report.md`, `cred_d3_checkpoint.md`) |
| Core Wiring & GPU Execution | Swarm worker `@sched-b2` (`train_slam.py` minimal choice/flush delegation, `phase2_dbg` workcopy, serialized GPU `bd_r2` & `bdg_r2` runs + NVS/forgetting eval) |
| Post-GPU TLS & Closure | Swarm worker `@gpu-emu` (pure-CPU 360 s TLS eval `tls_360s_phase_a_summary.json` & `DEC-056` ledger sync) |
| Reviewer | Independent read-only Swarm Reviewer `@verifier` (Pre-GPU Gate `#82` PASS + formal `REV-CRED-D3` in `docs/graduation/cred_d3_review.md` `ACCEPT WITH ERRATA` | Freeze Gate F1: `PASS — FREEZE`) |

## Links

- Prereg: [cred_d3_prereg.md](../../../../docs/graduation/cred_d3_prereg.md)
- Interface & checkpoints (`docs/arch`): [cred_d3_landing.md](../../../../docs/arch/cred_d3_landing.md) · [cred_d3_checkpoint.md](../../../../docs/arch/cred_d3_checkpoint.md) · [laptop_gpu_emulation.md](../../../../docs/arch/laptop_gpu_emulation.md)
- Implementation & CPU test gate: [cred_dynamic.py](../../../../utils/cred_dynamic.py) · [cred_slam_adapter.py](../../../../utils/cred_slam_adapter.py) · [cred_d2_test.py](../../../../scripts/cred_d2_test.py)
- Report: [cred_d3_report.md](../../../../docs/graduation/cred_d3_report.md)
- Independent Review (`REV-CRED-D3`): [cred_d3_review.md](../../../../docs/graduation/cred_d3_review.md) (`ACCEPT WITH ERRATA` | Freeze Gate F1: `PASS — FREEZE`)
- Plan snapshots: [before](../../../archive/plan_history/plan_history_phase_a_before_20261126.md) · [close](../../../archive/plan_history/plan_history_phase_a_close_20261126.md)
- Decision entry: [DEC-056](../../../decisions.md#dec-056-phase-a-a0--cred-d3--dens-g3--freeze-gate-f1结案与-stage-2-放行)
- Raw output (`output/…`): `output/graduation/phase2_dbg/bd_r2_attempt1_rc124/` (preserved failed cold start), `output/graduation/phase2_dbg/bd_r2/`, `output/graduation/phase2_dbg/bdg_r2/`, `output/graduation/phase2_dbg/tls_eval/tls_360s_phase_a_summary.json`

## Facts / interpretation / unknowns

- **Facts (independently verified in `REV-CRED-D3`)**:
  - **Code health & pure-CPU D02 sweep**: `train_slam.py` shrank `-29` net lines (`7503 -> 7474`), `training()=3072` (`0` delta), `0` new `CRED-D3` flags, `ros_bridge.py=1325` / `scene/__init__.py=2210` / frozen TB-1 `0` delta, `cred_dynamic=104` / `cred_slam_adapter=123 <= 150`. Pure-CPU D02 `fast_dis` (`dis_ultrafast@0.5`, `160×120`, `n=84`, `OMP=OPENBLAS=cv2=1`): `P95=7.69 ms` sweep / `7.64–9.57 ms` test `<= 10.0 ms` (flow `0.39 ms`), sparse `AUROC_g=0.7906 >= 0.71`, dense `0.8040`, `Rec@FPR5=0.4651 >= 0.25`, stationary-ped FP `-38.8%` (`3.43% -> 2.10%`); `7/7` `cred_d2_test.py` + `7/7` `cred_d1_test.py` PASS.
  - **Live-SLAM `bd_r2` (`B3a + CRED-D3`, `soft_floor=0.25`, `100.0 W / 1455 MHz` + `6144 MiB`, `0` hard stops, `0` leaks, `0` OOM, `ledger_closed=True`)**: `248` per-keyframe CSV rows (`243` timed + `5` neutral fallbacks); timed `n=243` `mean=11.51 ms`, `P50=9.67 ms`, **`P95=16.15 ms <= 20.0 ms`** (`-45.1%` vs `bd 29.42 ms`, `flow P95=1.17 ms`); beats `B3a` on ALL NVS splits (`in23 14.583` [`+0.017 dB`], `out105 12.593` [`+0.027 dB`], `all128 12.950` [`+0.025 dB`, `+0.035` vs `B0`], SSIM `0.5762`, LPIPS `0.5635`), $\Delta_{\mathrm{forget}}$ mean `-1.430` / med `-0.923` / P90 `+2.943 dB`, zero-replay `2.78%`, `iters=7,953`, `N_term=616,469`, **`16.80 iter/s` (`+7.01%` vs `B3a`)**, `torch 1442/3542 / nvsmi 4711 MiB`, 360 s TLS `acc=0.3924 m` (`-5.79%`), `comp=0.9102 m`, `chamfer=0.6513 m` (`+0.85%`), **`F1@0.10=0.4701` (`+0.0258` vs `B3a`)**.
  - **Live-SLAM `bdg_r2` (`B3a + CRED-D3 + DENS-G3`, `ledger_closed=True`, `0` hard stops/waivers)**: timed `n=243` `mean=11.96 ms`, `P50=10.13 ms`, **`P95=17.41 ms <= 20.0 ms`** (`-47.0%` vs `bdg 32.87 ms`), `248` CSV rows, `in23 14.199` (`+0.341 dB` vs `bdg`), `all128 12.410` (`+0.623 dB` vs `bdg`), $\Delta_{\mathrm{forget}}$ P90 `+1.901 dB`, `N_term=552,935 <= 593,098`, `15.60 iter/s` (`-0.64%`), TLS `acc=0.3540 m` (`-15.02%`), `chamfer=0.6233 m` (`-3.49%`), `F1@0.10=0.4561` (`+0.0117`).
  - **Errata & denominator reconciliation (`REV-CRED-D3`)**: `REV-CRED-D2` `D-E1..D-E3` CLOSED; `D3-E1` (`bd_r2` `Delta_forget` P90 `+2.943 dB` misses `< +2.5 dB` prereg bar, near `B3a +2.920 dB`; `bdg_r2` passes at `+1.901 dB`); `D3-E2` (`dt_prev_ms == 500.0 ms` clamped on `243/243` timed rows due to Oxford `~1.45 s` stride -> `q_mean = 0.4436 / 0.4449` timed `n=243`, `0.4548 / 0.4561` all `n=248`; `odom_desawtooth=0/0` under causal replay).
- **Interpretation**: `CRED-D3` (`fast_dis`, `soft_floor=0.25`, 10-col CSV) clears Freeze Gate F1 cleanly (**`PASS — FREEZE`**) and is ready for Stage 2 M3DGR D01/D02 (nominal `15–30 Hz` stride) and Track B unseen-category evaluation.
- **Unknown / not measured**: Track B unseen-category macro-F1, pixel-accurate known-pedestrian F1, real ROS bag `odom_desawtooth > 0`, Stage 2 M3DGR D01/D02 dynamic anti-ghosting, and 3-seed variance (`G8`) remain strictly **`not_measured`** (`G15` & `G17` stay **`open`**).

## Launch ledger (every launch incl. failed / partial; missing log = unknown)

| # | UTC | Command snapshot | Touched CUDA | Outcome |
|---|---|---|---|---|
| 1 | 2026-11-27 | Pure-CPU D02 5-preset optical flow sweep + `cred_d2_test.py` (`7/7`) + `cred_d1_test.py` (`7/7`) | no (`0 GPU`) | **PASS** — locked `fast_dis = dis_ultrafast@0.5` (`P95=7.64–9.57 ms <= 10.0 ms`, `AUROC_g=0.7906`, `Rec@FPR5=0.4651`, `84` CSV rows; Pre-GPU Gate `#82` PASS) |
| 2 | 2026-11-26T23:32Z | `train_phase2_dbg.sh --arm bd_r2` attempt 1 (`output/graduation/phase2_dbg/bd_r2_attempt1_rc124/`) | yes (`100W/1455MHz/6GB`) | **FAILED (`rc=124` at `479.91 s` during teardown after `Training complete.`)** — `27 s` cold SMR-HDD startup before `READY`; `P95=19.18 ms`, `248` CSV rows; preserved untouched |
| 3 | 2026-11-26T23:44Z | `train_phase2_dbg.sh --arm bd_r2` + `eval_sched_b2.py` (`output/graduation/phase2_dbg/bd_r2/`) | yes (`100W/1455MHz/6GB`) | **PASS (`rc=0`, `470.96 s`)** — `0` hard stops/leaks/OOM, `ledger_closed=True`, `P95=16.15 ms`, `in23 14.583`, `16.80 iter/s` |
| 4 | 2026-11-27T00:04Z | `train_phase2_dbg.sh --arm bdg_r2` + `eval_sched_b2.py` (`output/graduation/phase2_dbg/bdg_r2/`) | yes (`100W/1455MHz/6GB`) | **PASS (`rc=0`, `469.61 s`)** — `0` hard stops/leaks/OOM, `ledger_closed=True`, `P95=17.41 ms`, `in23 14.199`, `N_term=552,935` |
| 5 | 2026-11-27T00:16Z | `CUDA_VISIBLE_DEVICES="" oxford_eval_geometry.py` (`bd_r2` `170.9 s` & `bdg_r2` `121.2 s`, `gradient_roster.json` closed) | no (`0 GPU`) | **PASS** — `bd_r2`: `acc 0.3924 m (-5.79%)`, `F1@0.10 0.4701 (+0.0258)`; `bdg_r2`: `acc 0.3540 m (-15.02%)`, `chamfer 0.6233 m (-3.49%)`, `F1@0.10 0.4561 (+0.0117)` |
