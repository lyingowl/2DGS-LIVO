# Independent Scientific & Code-Health Review — `REV-SCHED-B2`

- **Reviewed Experiment**: `SCHED-B2` (Phase 2 GPU Integration Round 1, [goal_tree.md](../../research/goal_tree.md) row `G14`, Module B / Innovation II)
- **Reviewed Artifacts**:
  - Pre-registration: [sched_b2_prereg.md](sched_b2_prereg.md)
  - Architect Landing & Close Checkpoint: [sched_b2_landing.md](../arch/sched_b2_landing.md) · [sched_b2_checkpoint.md](../arch/sched_b2_checkpoint.md)
  - Pilot Report: [sched_b2_report.md](sched_b2_report.md)
  - GPU Emulation Spec: [laptop_gpu_emulation.md](../arch/laptop_gpu_emulation.md)
  - Code & Runners: [utils/sched_slam_adapter.py](../../utils/sched_slam_adapter.py), [train_slam.py](../../train_slam.py), [scripts/sched_b2_test.py](../../scripts/sched_b2_test.py), [build_sched_b2_workcopy.py](../../cross_dataset/oxford_spires/sched_b2/build_sched_b2_workcopy.py), [train_sched_b2.sh](../../cross_dataset/oxford_spires/sched_b2/train_sched_b2.sh), [eval_sched_b2.py](../../cross_dataset/oxford_spires/sched_b2/eval_sched_b2.py)
  - Persisted Raw Runs: `output/graduation/sched_b2/{b0,b0_r2,b1_r2}/`
- **Reviewer**: Independent Swarm Reviewer (`@verifier`, strict role separation per [protocol.md](../../research/protocol.md) §2 — zero edits to authors' code, configs, raw outputs, or reports)
- **Date (UTC)**: 2026-11-26
- **Formal Verdict**: **`ACCEPT WITH ERRATA`** (Stage 1 pilot evidence accepted as honest, reproducible, and leak-free with 3 disclosed non-blocking errata below; **`G14` remains open / NOT graduated** pending `SCHED-B2-R2` `in23` NVS & mean-$\Delta_{\mathrm{forget}}$ follow-up).

---

## 1. Independent Code-Health, AST & Isolation Audit (`code_health.md`)

Executed independently by Reviewer (`python3 research/tools/code_metrics.py`, `CUDA_VISIBLE_DEVICES="" python3 scripts/sched_b2_test.py`, AST walk, `git diff`, `build_sched_b2_workcopy.py --check`, `check_links.py`):

| Gate / Invariant | Budget / Requirement | Independent Reviewer Observation | Status |
| --- | --- | --- | --- |
| `train_slam.py` total lines | `<= 7359` (`<= +20` waiver vs 7339 HEAD) | **`7343`** (`+4` vs HEAD / `+17` vs 7326 pre-edit WT) | **PASS** |
| `train_slam.py` longest fn `training()` | `<= 3109` (no `training()` waiver) | **`3100`** (`-9` net shrinkage via 1-line `build_replay_pool` hook at `L3882`) | **PASS** |
| `train_slam.py` CLI flags | 5 flags tagged `[SCHED-B2, experimental]`, default OFF | Verified at `train_slam.py:6997-7006`: `--sched_b2_mode` (`default='off'`), `--sched_b2_use_is_weights` (`default=False`), `--sched_b2_u_floor` (`default=6`), `--sched_b2_p_replay_base` (`default=0.35`), `--sched_b2_snapshot_every` (`default=0`); total flags `241` | **PASS** |
| `scene/__init__.py` delta | `0` lines changed (`2201`) | `lines=2201`, `git diff --stat` empty (`0` delta) | **PASS** |
| Other core SLAM files (`ros_bridge.py`, `replay_bridge.py`, `scene/gaussian_model.py`, `gaussian_renderer/__init__.py`) | `0` delta | `git diff --stat` empty (`0` delta across all 4 files) | **PASS** |
| Frozen reference `output/stage_sota/gs_a6/source/repo` | `0` changes (TB-1) | Untouched (directory mtime `Nov 6 03:01`) | **PASS** |
| `utils/sched_slam_adapter.py` AST function lengths | All functions `<= 150` lines | `40` functions/methods; longest `stats` = **`67` lines** (`note_step`=53, `build_replay_pool`=50, `choose_camera`=47) | **PASS** |
| Pure-CPU parity suite `scripts/sched_b2_test.py` | All tests PASS, `0` CUDA | Independently ran `CUDA_VISIBLE_DEVICES="" python3 scripts/sched_b2_test.py` -> **`5/5` PASS** (`scripts/sched_b2_test.py` 15 fns, max 66 lines) *(note: `/home/zcyf/anaconda3` is outside sandbox mount, so verifier executed `/usr/bin/python3`)* | **PASS** |
| R3-layered workcopy consistency | `--check` passes | `python3 cross_dataset/oxford_spires/sched_b2/build_sched_b2_workcopy.py --check` -> `sched_b2 workcopy/patch consistent` | **PASS** |
| Markdown link hygiene | `0` new broken links in SCHED-B2 docs | `python3 research/tools/check_links.py` (`links=7809`): `0` broken links in `sched_b2_report.md` and `sched_b2_checkpoint.md` (only the 5 pre-existing unmounted external archive refs under `research/archive/`) | **PASS** |

---

## 2. Independent Raw-Artifact Cross-Verification (Arm B0 vs Arm B1)

All reported metrics in [sched_b2_report.md](sched_b2_report.md) were independently recomputed directly from persisted raw artifacts under `output/graduation/sched_b2/{b0,b0_r2,b1_r2}/`:

### 2.1 Launch Integrity, Isolation & Zero Post-Replay Offline Training
- **Preserved failed HDD attempt (`b0/`)**: Verified `output/graduation/sched_b2/b0/governance/guard_status.json` (`exit_code=124`, `elapsed_sec=479.89 s`, `watermark.status="missing"`) and `gpu_telemetry.jsonl` (`418` samples, VRAM `734–1075 MiB`). Truthfully documented in Launch Ledger row #2.
- **Completed paired runs (`b0_r2/` vs `b1_r2/`)**:
  - `governance/guard_status.json`: B0 `exit_code=0`, `477.966 s`, `post_hard_overrun_sec=0.0`, `consumed_progress_max=359.9959 s`; B1 `exit_code=0`, `470.610 s`, `post_hard_overrun_sec=0.0`, `consumed_progress_max=359.9959 s`.
  - `governance/leak_watchdog_status.json`: BOTH arms `status="clean"`, **`leaks_detected=0`**, `child_exit_code=0`, `r4_events=103,466` (B0) / `108,924` (B1).
  - `model/tmr_r3/terminal/manifest.json`: BOTH arms verified `stop_gate_valid=True`, `map_mutation_after_deadline=False`, `out_of_bounds_completions=[]`, `overrun_contaminated=False`, `iteration=7213` (B0, matches `terminal_007213.pth`) and `iteration=7884` (B1, matches `terminal_007884.pth`). **Zero post-replay offline training independently confirmed.**
  - Private `roscore` cleanup: verified `0` lingering `roscore` processes (`pgrep -af roscore` empty).
  - Identical launcher invocation (`governance/actual_train_command.json`): both arms invoked `utils.gpu_laptop_emu --device 0 --vram-limit-mib 6144 --no-hw-lock --run-script .../train_slam.py` with identical `--seed 1`, `--window_size 32`, `--history_replay_capacity 32`, `--sched_b2_snapshot_every 1`, differing strictly on the pre-registered Arm B0 vs Arm B1 flags.

### 2.2 Laptop RTX 3060 6 GB Emulation Telemetry
Independently parsed `gpu_telemetry.jsonl` (`470` / `467` 1 Hz records) and `gpu_telemetry_summary.json`:
- **Active hardware lock**: Both arms confirmed `active_throttle_mode="external_hw_lock"`, `vram_cap.fraction=0.5` (`6144 / 12288 MiB`, `effective_allocator_limit_mib=6018.125`), `power_limit_w=100.0 W`, `median = max graphics_clock_mhz = 1455.0 MHz`.
- **Power & System VRAM**:
  - Arm B0 (`b0_r2`): power med `54.47 W` / max `59.99 W`; `nvidia-smi` VRAM min/med/peak **`805.0 / 2631.5 / 4689.0 MiB`**.
  - Arm B1 (`b1_r2`): power med `54.99 W` / max `59.55 W`; `nvidia-smi` VRAM min/med/peak **`721.0 / 2517.0 / 4071.0 MiB`** (`-618.0 MiB` peak vs B0; `0` OOM).

### 2.3 Anti-Starvation, Online Forgetting, NVS-128 & Throughput Cross-Check

| Metric (Independent Raw Re-computation) | Arm B0 (`b0_r2`) | Arm B1 (`b1_r2`) | Matches Report? |
| --- | ---: | ---: | :---: |
| Evicted zero-replay (`history_replay_summary.json`) | `112 / 216` (`51.85%`) | **`7 / 216` (`3.24%`)** | Exact |
| Replayed unique evicted UIDs | `104 / 216` | **`209 / 216`** | Exact |
| Terminal window `min / p10 / med / max` updates | `1 / 2.1 / 7.5 / 15` | **`6 / 6.1 / 9.0 / 22`** | Exact |
| Tier counts (`three_tier`) | N/A (`mode=off`) | `T1_urg=497, T1_flr=997, T2_win=4484, T3_rep=1906` | Exact |
| Clipped IS weights (`min / med / mean / max`) | `1.0 / 1.0 / 1.0 / 1.0` | `0.615 / 1.000 / 0.998 / 1.761` | Exact |
| `forgetting_per_frame.csv` (`n=216`, `0` MD5 mismatches): `PSNR_leave` / `PSNR_final` | `16.432` / `17.977 dB` | `16.439` / `17.609 dB` | Exact |
| Online $\Delta_{\mathrm{forget}}$ mean / med / P90 (dB) | `-1.546` / `-0.892` / `+2.841` | **`-1.170`** / **`-1.053`** / `+3.556` | Exact |
| Positive / Severe (`>1.5 dB`) forgetting rate | `57/216` (`26.4%`) / `39/216` (`18.1%`) | **`48/216` (`22.2%`)** / **`37/216` (`17.1%`)** | Exact |
| Official NVS `in23` (DEC-014 primary) PSNR mean / med / SSIM / LPIPS | `14.724` / `16.375` / `0.5945` / `0.5309` | `14.451` / `15.461` / `0.5558` / `0.5657` | Exact |
| Official NVS `out105` PSNR mean / med / SSIM / LPIPS | `12.519` / `11.961` / `0.5771` / `0.5117` | `12.634` / `11.766` / `0.5628` / `0.5430` | Exact |
| Official NVS `all128` PSNR mean / med / SSIM / LPIPS | `12.915` / `12.450` / `0.5802` / `0.5152` | `12.960` / `12.723` / `0.5616` / `0.5470` | Exact |
| `official_to_online` Sim3 (`references_360s.json`) | `scale=10.496032`, `n=13`, `rot_med=0.795 deg` | `scale=10.496032`, `n=13`, `rot_med=0.795 deg` | Exact |
| `fps_log.csv` (`n=84` windows) med / P10 / mean (`iter/s`) | `16.300` / `13.860` / `17.171` | `16.300` / `13.460` / `18.767` | Exact |

---

## 3. Audit Errata & Findings (Basis for `ACCEPT WITH ERRATA`)

None of the following 3 items invalidates the Stage 1 scientific observations or warrants re-running GPU, but all 3 must stay attached to the `SCHED-B2` record:

1. **Erratum E1 — `torch_alloc_max` / `torch_reserved_max` Not Independently Re-Derivable from Persisted `r4/`**:
   - [sched_b2_report.md](sched_b2_report.md) §4.4 cites `torch_alloc_max = 988.0 / 1028.1 MiB` and `torch_reserved_max = 3854.0 / 3166.0 MiB` attributed to `r4`.
   - Independent inspection confirmed that raw `r4/events.jsonl` was not copied out of `/dev/shm/sched_b2_run/` before tmpfs cleanup; only `r4/integrity_service.json` was persisted (where `checks.resources.status == "insufficient"` and `observations == {}`). Consequently, those two PyTorch allocator figures cannot be independently re-verified from persisted disk artifacts (mark as `unverified_in_persisted_r4`), whereas system-level 1 Hz `nvidia-smi` VRAM (`gpu_telemetry.jsonl`: B0 peak `4689.0 MiB`, B1 peak `4071.0 MiB`, `0` OOM under `6144 MiB` fraction `0.5`) **is** fully persisted and verified.
   - *Action for `SCHED-B2-R2`*: Either persist a compact `r4/resource_peaks.json` summary before cleaning `/dev/shm` or log `torch.cuda.max_memory_allocated()` / `max_memory_reserved()` into `gpu_telemetry_summary.json`.
2. **Erratum E2 — Arm B1 R4 Cloud Shutdown-Drain Race (`cloud:10434`, Disclosed by Author)**:
   - Independently verified in `output/graduation/sched_b2/b1_r2/r4/integrity_service.json` (`integrity.status="invalid"`, 3 errors exclusively on `2122e66dfb7948c4a10a3cf3cec9ca1e:cloud:10434`) and raw `eval_sched_b2/gradient_roster.json` (`ledger_closed=False`, `gradient_attribution_closed=False`).
   - All RGB gradient attribution counters on Arm B1 are independently verified 100% clean (`7,857/7,857` resolved, `248` unique cameras, `0` missing/unresolved/conflicts/chain errors/post-checkpoint events/leaks), and the derived RGB-verified roster yields the exact same `official_to_online` Sim3 transform (`scale=10.496032`, `n=13`) as Arm B0. Acceptable for Stage 1 NVS-only evaluation; must be resolved in the frozen `GS-A5` drain path before claiming closed cloud+RGB attribution for TLS geometry.
3. **Erratum E3 — Effective vs Selected Replay Count Accounting & Ephemeral Path Strings**:
   - `forgetting_per_frame.csv` tallies `replays_after_leave` from `history_replay_log.csv` (all *selected* replay steps: `1,810` B0 / `1,906` B1), whereas `sched_b2_adapter.replay_updates_total` counts *effective* optimizer steps (`1,804` B0 / `1,899` B1). The `6` / `7` difference corresponds to skipped optimizer steps (`7213 - 7189 = 24` total skips on B0; `7884 - 7857 = 27` on B1); zero-replay UID counts (`112/216` vs `7/216`) are unaffected. Future summaries should label `selected` vs `effective` replay counts explicitly, and note that runtime `/dev/shm/sched_b2_run/...` paths inside JSON logs map to persisted `output/graduation/sched_b2/{b0_r2,b1_r2}/`.

---

## 4. Scientific Qualification & Graduation Gate Verdict

- **What `SCHED-B2` Stage 1 proves (Category A / Track C verified)**:
  1. The Module B adapter cleanly integrates into online 2DGS SLAM with `0` edits to `scene/__init__.py`, `-9` lines in `training()`, `5/5` CPU parity tests, `0` test leaks, and `0` OOM under a strict `6144 MiB` hardware-locked (`100 W / 1455 MHz`) Laptop RTX 3060 emulation profile.
  2. Anti-starvation and window-floor mechanisms work as designed in real online GPU training: evicted zero-replay rate dropped from **`51.85%` → `3.24%`** (`< 5%` PASS), terminal window `min_updates` rose from **`1` → `6`** (`>= u_floor` PASS), positive-forgetting frame fraction decreased (`26.4%` → `22.2%`), median $\Delta_{\mathrm{forget}}$ improved (`-0.892` → `-1.053 dB`), total steps increased `+9.3%` (`7,213` → `7,884`) with `0.0%` median `iter/s` drop, and system peak VRAM decreased `-618 MiB` (`4689` → `4071 MiB`).
- **What `SCHED-B2` Stage 1 does NOT yet prove (keeps `G14` open)**:
  1. Primary DEC-014 `in23` held-out NVS dipped slightly (`14.724` → `14.451 dB`, `-0.273 dB`; SSIM `0.5945` → `0.5558`; LPIPS `0.5309` → `0.5657`), while `out105` gained `+0.115 dB` and `all128` gained `+0.045 dB` mean / `+0.274 dB` median.
  2. Mean $\Delta_{\mathrm{forget}}$ was `-1.170 dB` (meeting `<= 1.5 dB` absolute, but `+0.376 dB` higher than B0's `-1.546 dB` due to the coverage-vs-depth trade-off across `209` vs `104` replayed frames).
  3. Absolute `fps_log.csv` median `iter/s` (`16.30`, P10 `13.86 / 13.46`) was below the `>= 20` (`P10 >= 15`) target on **both** arms under the `100 W / 1455 MHz` lock.
  4. Single seed (`seed=1`), TLS geometry (`not_measured`), M3DGR D01 Stage 2 (`not_measured`), and `A5` gradient projection (`not_measured`).
- **Reviewer Sign-Off**: **`ACCEPT WITH ERRATA`**. Ready for Coordinator ledger update (`SCHED-B2` Stage 1 closed as honest mixed-result pilot; next recommended step: `SCHED-B2-R2` ablating `--sched_b2_use_is_weights` OFF / tighter clip and `n_replay_sat` tuning before scaling to 3-seed / TLS / D01).
