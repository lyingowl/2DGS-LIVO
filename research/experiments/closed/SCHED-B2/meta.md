# Experiment dossier: SCHED-B2

- Goal (`research/goal_tree.md` row): `G14`   Step card: Phase 2 GPU Integration Round 1 — wire hardened [sched_budget.py](../../../../utils/sched_budget.py) behind [sched_slam_adapter.py](../../../../utils/sched_slam_adapter.py) & 5 `[SCHED-B2, experimental]` default-OFF flags; paired Oxford-Spires `360 s` Pilot Stage 1 (`Arm B0 baseline_b5` vs `Arm B1 sched_b2_a4`, `seed=1`, zero post-replay offline training, user-locked Laptop RTX 3060 6 GB emulation `100 W / 1455 MHz` + `6144 MiB` cap)
- Architect: landing note [sched_b2_landing.md](../../../../docs/arch/sched_b2_landing.md) · close checkpoint [sched_b2_checkpoint.md](../../../../docs/arch/sched_b2_checkpoint.md) (`train_slam.py=7343 <= 7359`, `training()=3100 <= 3109`, `flags=241`, `scene/__init__.py=2201` 0 delta)
- Status: **`closed_limited` (`ACCEPT WITH ERRATA` by independent `REV-SCHED-B2`)** — mechanism, anti-starvation, zero-leak isolation, and zero-OOM 6 GB emulation **PASSED**; `in23` held-out NVS (`-0.273 dB`), relative mean $\Delta_{\mathrm{forget}}$ (`-1.170` vs B0 `-1.546 dB`), and absolute `iter/s` (`16.30 < 20` on both arms under `100 W / 1455 MHz` lock) are mixed/not met, so **`G14` stays open** pending `SCHED-B2-R2` (IS-weight OFF / tighter clip + `n_replay_sat` ablation)
- Opened / closed (UTC): 2026-11-24 / 2026-11-26
- Plan section: `plan.md` `[PHASE2-CORE]` (`#phase2-core`)   Snapshots: [before](../../../archive/plan_history/plan_history_sched_b2_before_20261124.md) · [close](../../../archive/plan_history/plan_history_sched_b2_close_20261126.md)
- Resource class: CPU parity pre-gate (`5/5` PASS) + Paired GPU Stage 1 (`2 × <= 480 s` train + `2 × <= 24 s` NVS/forgetting eval on Desktop RTX 3060 hardware-locked to `100 W / 1455 MHz` + `6144 MiB` cap)   Budget / stop rule: Hard stop on `b1_leak_watchdog > 0`, VRAM `> 4.5 GB`/OOM, or `> 15%` median `iter/s` drop vs `Arm B0` (all passed on `b0_r2` & `b1_r2`; initial `b0` HDD attempt hit `480 s` guard `exit 124` before READY and is preserved untouched)

## Roles and actual tools (record substitutions/absences truthfully)

| Role | Tool / model / session id |
|---|---|
| Planner | AGY Intake Session (`952c198c-1d05-4fdf-a33e-12d6ea120a38`, 2026-11-24) → Swarm Coordinator (`2026-11-26` user-approved GPU execution & round close) |
| Architect | AGY Intake Session (`sched_b2_landing.md`) + Swarm worker `@sched-b2` (`sched_b2_checkpoint.md`, verified by `@verifier` via `code_metrics.py`) |
| GPU Emulation | Swarm worker `@gpu-emu` (`utils/gpu_laptop_emu.py`, `scripts/sched_b2_gpu_profile_check.py`, `docs/arch/laptop_gpu_emulation.md`; verified PASS by `@verifier`) |
| Coder | Swarm worker `@sched-b2` (`utils/sched_slam_adapter.py`, `train_slam.py` hooks, `scripts/sched_b2_test.py`, `cross_dataset/oxford_spires/sched_b2/*`, Stage 1 GPU runs & `sched_b2_report.md`) |
| Reviewer | Independent read-only Swarm Reviewer `@verifier` (`REV-SCHED-B2` in `docs/graduation/sched_b2_review.md`, `ACCEPT WITH ERRATA`, zero edits to code/outputs/reports) |
| Ledger Sync | Swarm worker `@lit-audit` (atomic post-review archive & global ledger sync; verified by `@verifier`) |
| Hypothesis agents | N/A (Phase 2 Module B GPU pilot derived from `DIAG-B` & `SCHED-B1`) |

## Links

- Prereg: [sched_b2_prereg.md](../../../../docs/graduation/sched_b2_prereg.md)
- Interface & checkpoints (`docs/arch`): [sched_b2_landing.md](../../../../docs/arch/sched_b2_landing.md) · [sched_b2_checkpoint.md](../../../../docs/arch/sched_b2_checkpoint.md) · [laptop_gpu_emulation.md](../../../../docs/arch/laptop_gpu_emulation.md)
- Upstream standalone module & adapter: [sched_budget.py](../../../../utils/sched_budget.py) · [sched_slam_adapter.py](../../../../utils/sched_slam_adapter.py) · [sched_b2_test.py](../../../../scripts/sched_b2_test.py)
- Report: [sched_b2_report.md](../../../../docs/graduation/sched_b2_report.md)
- Independent Review (`REV-SCHED-B2`): [sched_b2_review.md](../../../../docs/graduation/sched_b2_review.md) (`ACCEPT WITH ERRATA`)
- Plan snapshots: [before](../../../archive/plan_history/plan_history_sched_b2_before_20261124.md) · [close](../../../archive/plan_history/plan_history_sched_b2_close_20261126.md)
- Decision entry: [DEC-052](../../../decisions.md#dec-052-sched-b2-stage-1-gpu-试点结案accept-with-errata与并行预研包汇总)
- Raw output (`output/…`): `output/graduation/sched_b2/b0/` (preserved failed HDD attempt), `output/graduation/sched_b2/b0_r2/` (Arm B0 `baseline_b5`), `output/graduation/sched_b2/b1_r2/` (Arm B1 `sched_b2_a4`)

## Facts / interpretation / unknowns

- **Facts (verified independently in `REV-SCHED-B2`)**:
  - **Code health & isolation**: `train_slam.py` = `7343` lines (`<= 7359`), `training()` = `3100` (`-9`), `flags` = `241` (`5` new default-OFF `[SCHED-B2, experimental]` flags), `scene/__init__.py` = `2201` (`0` delta), `ros_bridge.py` / `replay_bridge.py` / `scene/gaussian_model.py` / `gaussian_renderer/__init__.py` / `output/stage_sota/gs_a6/source/repo` all `0` delta; `utils/sched_slam_adapter.py` AST max fn `67 <= 150`; `scripts/sched_b2_test.py` `5/5` PASS; `build_sched_b2_workcopy.py --check` consistent; `b1_leak_watchdog = 0` leaks on both arms; `stop_gate_valid=True`, `map_mutation_after_deadline=False` (zero post-replay offline training).
  - **Hardware emulation (1 Hz `nvidia-smi` telemetry)**: Both arms ran under `active_throttle_mode="external_hw_lock"`, `power_limit_w=100.0 W`, `median=max graphics_clock_mhz=1455.0 MHz`, strict `6144 MiB` cap (`fraction=0.5`, `effective_allocator_limit_mib=6018.125`), `0` OOM; system `nvidia-smi` peak VRAM `4689.0 MiB` (B0) vs **`4071.0 MiB` (B1, `-618 MiB`)**.
  - **Anti-starvation & online forgetting (`216/216` evicted train frames, `0` MD5 mismatches)**: Evicted zero-replay rate **`51.85%` (`112/216`) → `3.24%` (`7/216`)** (`< 5%` PASS); terminal live-window `min_updates` **`1 → 6`** (`>= u_floor` PASS, `p10: 2.1 → 6.1`, `med: 7.5 → 9.0`); total steps `+9.3%` (`7,213 → 7,884`; eff `7,189 → 7,857`); `fps_log.csv` median `16.30` vs `16.30 iter/s` (`0.0%` drop, relative PASS; abs `< 20` on both arms under `100 W / 1455 MHz`); online $\Delta_{\mathrm{forget}}$ mean `-1.546` (B0) vs **`-1.170 dB`** (B1, satisfies `<= 1.5 dB` abs, `+0.376 dB` vs B0), median `-0.892 → -1.053 dB`, positive-forgetting fraction `26.4% → 22.2%`, severe (`>1.5 dB`) `18.1% → 17.1%`.
  - **Official held-out NVS-128** (identical Sim3 `scale=10.496032`, `n=13`, zero post-replay offline training): primary `in23` (DEC-014) `14.724 → 14.451 dB` (`-0.273 dB`, SSIM `0.5945 → 0.5558`, LPIPS `0.5309 → 0.5657`); `out105` `12.519 → 12.634 dB` (`+0.115 dB`); `all128` mean `12.915 → 12.960 dB` (`+0.045 dB`) / median `12.450 → 12.723 dB` (`+0.274 dB`).
  - **3 Disclosed Non-Blocking Errata (attached per `REV-SCHED-B2`)**:
    - **E1**: `torch_alloc_max`/`torch_reserved_max` (`988.0/1028.1` & `3854.0/3166.0 MiB` in report) are `unverified_in_persisted_r4` because raw `r4/events.jsonl` was not persisted out of `/dev/shm` (`nvidia-smi` 1 Hz telemetry `4689/4071 MiB` & `0` OOM is fully persisted and verified).
    - **E2**: Arm B1 hit a pre-existing `GS-A5` `LatestCloudQueue` shutdown-drain race on a single terminal pointcloud occurrence (`cloud:10434:duplicate dequeued`), leaving raw `gradient_roster.json` `ledger_closed=False`; all `7,857/7,857` RGB steps and `248` cameras verified 100% clean with identical Sim3 via RGB-verified NVS roster.
    - **E3**: `forgetting_per_frame.csv` tallies *selected* replay counts (`1,810` B0 / `1,906` B1 from `history_replay_log.csv`) vs `sched_b2_adapter` *effective* optimizer replay counts (`1,804` / `1,899`); runtime `/dev/shm/sched_b2_run/...` paths inside JSON logs map to persisted `output/graduation/sched_b2/{b0_r2,b1_r2}/`.
- **Interpretation**: Stage 1 confirms that Module B's three-tier scheduler integrates cleanly with zero leaks/OOM and decisively eliminates evicted-frame starvation (`51.85% → 3.24%`) and window-tail starvation (`min_updates 1 → 6`) at lower peak VRAM (`-618 MiB`), while exposing a real coverage-vs-depth and IS-weight trade-off under Adam (`in23` `-0.273 dB`, mean $\Delta_{\mathrm{forget}}$ `-1.170` vs B0 `-1.546 dB`). Next candidate step is `SCHED-B2-R2` ablating `--sched_b2_use_is_weights` OFF / tighter clip `[0.5, 1.5]` and tuning `n_replay_sat` / `u_floor` before scaling to 3 seeds (`G8`), TLS geometry, and D01 Stage 2.
- **Unknown / not measured**: Stage 1 CPU cKDTree TLS surface geometry (`not_measured`, skipped per prereg §5); Stage 2 M3DGR Dynamic01 (`not_measured`, `/media/zcyf/新加卷` unmounted); 3-seed variance (`G8`, `not_measured`); `A5` first-order historical gradient projection (`not_measured`, deferred per prereg §3); PyTorch-level allocator peaks in persisted `r4/` (`unverified_in_persisted_r4`, E1).

## Launch ledger (every launch incl. failed / partial; missing log = unknown)

| # | UTC | Command snapshot | Touched CUDA | Outcome |
|---|---|---|---|---|
| 1 | 2026-11-26T07:17Z | `scripts/sched_b2_test.py` + `code_metrics.py` + `prepare_sched_b2.py` + `--write-argv-only` | no (`0 GPU`) | **PASS** (`5/5` CPU parity tests, `cuda_initialized=false`) |
| 2 | 2026-11-26T07:25Z | `train_sched_b2.sh --arm b0 --run-id 20261125T_sched_b2_b0` (`output/graduation/sched_b2/b0`) | yes (init only) | **FAILED (`exit 124`, 480 s guard timeout before READY)** — host `/dev/sda3` SMR HDD took `134.014 s` for a 1-row SQLite `COMMIT`; `0` opt steps, `0` leaks; preserved untouched |
| 3 | 2026-11-26T07:58Z | Read-only OS page-cache warm (`10,469` files, `1275.9 MB`) | no (`0 GPU`) | **PASS** (`1932.6 s`, zero replay modification) |
| 4 | 2026-11-26T08:31Z | `train_sched_b2.sh --arm b0 --run-id 20261125T_sched_b2_b0_r2 --run-dir /dev/shm/sched_b2_run/b0_r2` | yes (`100W/1455MHz/6GB`) | **PASS (`exit 0`, `477.97 s`)** — `359.996 s` source, `7,213` iters (`7,189` eff), `0` leaks, `216/216` leave snapshots, `gradient_attribution_closed=true`; persisted to `output/graduation/sched_b2/b0_r2/` |
| 5 | 2026-11-26T08:40Z | `train_sched_b2.sh --arm b1 --run-id 20261125T_sched_b2_b1_r2 --run-dir /dev/shm/sched_b2_run/b1_r2` | yes (`100W/1455MHz/6GB`) | **PASS (`exit 0`, `470.61 s`, w/ E2 cloud-drain erratum)** — `359.996 s` source, `7,884` iters (`7,857` eff), `0` leaks, `216/216` leave snapshots, `7,857/7,857` RGB clean; persisted to `output/graduation/sched_b2/b1_r2/` |
| 6 | 2026-11-26T08:51Z | `eval_sched_b2.py --run-dir /dev/shm/sched_b2_run/b0_r2 --arm b0` | yes (`23.69 s`) | **PASS (`exit 0`)** — official NVS-128 + `216/216` online $\Delta_{\mathrm{forget}}$ (`0` MD5 mismatches) |
| 7 | 2026-11-26T08:57Z | `eval_sched_b2.py --run-dir /dev/shm/sched_b2_run/b1_r2 --arm b1` | yes (`23.30 s`) | **PASS (`exit 0`)** — official NVS-128 + `216/216` online $\Delta_{\mathrm{forget}}$ (`0` MD5 mismatches, raw `gradient_roster.json` preserved untouched) |
