# Independent Scientific & Code-Health Review — `REV-SCHED-B2-R2`

- **Reviewed Experiment**: `SCHED-B2-R2` (Phase 2 GPU Integration Round 1 Follow-Up 1-Factor Ablation, [goal_tree.md](../../research/goal_tree.md) row `G14`, Module B / Innovation II)
- **Reviewed Artifacts**:
  - Pre-registration: [sched_b2_r2_prereg.md](sched_b2_r2_prereg.md)
  - Architect Landing & Close Checkpoint: [sched_b2_r2_landing.md](../arch/sched_b2_r2_landing.md) · [sched_b2_r2_checkpoint.md](../arch/sched_b2_r2_checkpoint.md)
  - Follow-Up Report: [sched_b2_r2_report.md](sched_b2_r2_report.md)
  - Dossier: [SCHED-B2-R2/meta.md](../../research/experiments/closed/SCHED-B2-R2/meta.md)
  - Upstream Baseline: [sched_b2_report.md](sched_b2_report.md) · [sched_b2_review.md](sched_b2_review.md) (`b0_r2`, `b1_r2`)
  - Code & Runners: [utils/sched_budget.py](../../utils/sched_budget.py), [utils/sched_slam_adapter.py](../../utils/sched_slam_adapter.py), [utils/gpu_laptop_emu.py](../../utils/gpu_laptop_emu.py), [train_slam.py](../../train_slam.py), [scripts/sched_b2_test.py](../../scripts/sched_b2_test.py), [build_sched_b2_workcopy.py](../../cross_dataset/oxford_spires/sched_b2/build_sched_b2_workcopy.py), [prepare_sched_b2.py](../../cross_dataset/oxford_spires/sched_b2/prepare_sched_b2.py), [eval_sched_b2.py](../../cross_dataset/oxford_spires/sched_b2/eval_sched_b2.py)
  - Persisted Raw Runs: `output/graduation/sched_b2_r2/{b2a_attempt1_emu_bug,b2a,b2b}/` and `output/graduation/sched_b2/{b0_r2,b1_r2}/`
- **Reviewer**: Independent Read-Only Scientific & Code-Health Reviewer (`REV-SCHED-B2-R2`, `research` subagent conversation `53649adc-e57a-4ae9-b574-246a36e5b05a`, strict role separation per [protocol.md](../../research/protocol.md) §2 — zero edits to code, configs, raw outputs, or docs)
- **Date (UTC)**: 2026-11-26
- **Formal Verdict**: **`ACCEPT WITH ERRATA`**
  - **Scientific & Telemetry Acceptance**: All Stage 1 `B2a` and `B2b` measurements, CPU parity gates, code-health budgets, hardware-locked Laptop RTX 3060 6 GB emulation, zero-leak isolation, zero post-replay offline training, and `REV-SCHED-B2` Errata **E1**/**E3** closures are independently verified **100% exact** against persisted raw artifacts (with non-blocking errata E2-R2 and E4 documented below).
  - **Goal Gate (`G14`) Verdict**: **`G14` STAYS OPEN (Stage 1 prereg `in23 >= B0` NOT MET)**. Mechanism, anti-starvation (`1.85% < 5%`), spatial-anchor retention (`min_uid=13`, `E/M/L=10/5/17`), forgetting-tail reduction (`P90 +2.445 dB`, severe `16.2%`), and `<= 15%` speed-drop gates **PASSED**, but `B2b` scored `in23 = 14.522 dB` (`-0.202 dB` vs `B0 = 14.724 dB`) and `out105 = 12.241 dB` (`-0.278 dB` vs `B0 = 12.519 dB`), requiring `SCHED-B2-R3` (`anchor_slots=24 + IS ON` / `u_floor` tuning or multi-module `CRED-D2` / `DENS-G2` integration) plus 3-seed `G8`, TLS geometry, and M3DGR `D01` Stage 2.

---

## 1. Independent Code-Health, AST & Isolation Audit (`code_health.md`)

Independently executed by Reviewer (`python3 research/tools/code_metrics.py`, AST inspection, `git diff --stat`, `CUDA_VISIBLE_DEVICES="" python3 scripts/sched_b2_test.py`, `build_sched_b2_workcopy.py --check`, `check_links.py`):

| Gate / Invariant | Budget / Requirement | Independent Reviewer Observation | Status |
| --- | --- | --- | --- |
| `train_slam.py` total lines | `<= 7359` (vs `7343` pre-R2) | **`7345`** (`+2` lines) | **PASS** |
| `train_slam.py` longest fn `training()` | `<= 3109` (`0` edits) | **`3100`** (`0` delta) | **PASS** |
| `train_slam.py` CLI flags | `242` total; `--sched_b2_anchor_slots` `[SCHED-B2-R2, experimental]`, default `0` | Verified `flags=242`; `--sched_b2_anchor_slots` (`type=int, default=0`, `[SCHED-B2-R2, experimental]`) at `train_slam.py:7007-7008` | **PASS** |
| `scene/__init__.py` delta | `0` edits (`2201` lines) | `lines=2201`, `git diff --stat -- scene/__init__.py` empty (`0` delta) | **PASS** |
| Other core SLAM files (`ros_bridge.py`, `replay_bridge.py`, `scene/gaussian_model.py`, `gaussian_renderer/__init__.py`) | `0` delta | `1319 / 967 / 1285 / 286` lines; `git diff --stat` empty across all 4 files | **PASS** |
| Frozen reference `output/stage_sota/gs_a6/source/repo` | Untouched (TB-1) | Untouched (latest source mtimes `Nov 6 03:01–03:04`, pycache `Nov 11 21:35–21:36`) | **PASS** |
| `utils/sched_budget.py` AST max fn length | All functions `<= 150` lines | Max **`85`** lines (`_offer_locked` L375–459; `_offer_dual_subpool_locked` = `63` L469–531) | **PASS** |
| `utils/sched_slam_adapter.py` AST max fn length | All functions `<= 150` lines | Max **`69`** lines (`stats` L475–543; `note_step`=`53`, `build_replay_pool`=`52`, `choose_camera`=`47`) | **PASS** |
| `utils/gpu_laptop_emu.py` AST max fn length | All functions `<= 150` lines | Max **`61`** lines (`acquire` L351–411; `verify_vram_ceiling`=`59`, `main`=`58`) | **PASS** |
| Pure-CPU unit & parity suite `scripts/sched_b2_test.py` | All tests PASS, `0` CUDA | Independently ran `CUDA_VISIBLE_DEVICES="" python3 scripts/sched_b2_test.py` -> **`6/6 PASS`** *(note: `scripts/tests/test_sched_b1.py` requires `rospy` & `/home/zcyf/anaconda3` outside sandbox mount, so not re-run inside sandbox)* | **PASS** |
| R3-layered workcopy consistency | `--check` passes | `python3 cross_dataset/oxford_spires/sched_b2/build_sched_b2_workcopy.py --check` -> `sched_b2 workcopy/patch consistent` | **PASS** |
| Markdown link hygiene | `0` broken links in `SCHED-B2-R2` docs; repo-wide `check_links.py` | **0 broken links** across all 5 `SCHED-B2-R2` docs (`sched_b2_r2_landing.md`, `sched_b2_r2_prereg.md`, `sched_b2_r2_report.md`, `sched_b2_r2_checkpoint.md`, `meta.md`). **However**, repo-wide `python3 research/tools/check_links.py` exited **`1`** (`new_broken=191`) due to `186` unrewritten root-relative links in `research/archive/plan_history/plan_history_sched_b2_r2_before_20261126.md` + 5 pre-existing archive refs (see Erratum E4). | **PASS w/ Erratum E4** |

---

## 2. Independent Raw-Artifact Cross-Verification (`output/graduation/sched_b2_r2/` & `sched_b2/`)

### 2.1 Failed Attempt, Launch Integrity, Isolation & Zero Post-Replay Offline Training
- **Preserved failed `b2a` attempt 1 (`b2a_attempt1_emu_bug/`)**:
  - `governance/guard_status.json`: `exit_code=1`, `elapsed_sec=0.1516 s` (`0.15 s`), `ready_wall_sec=null`, `watermark.status="missing"`.
  - `train_console.log`: `AttributeError: __enter__` at `utils/gpu_laptop_emu.py:914` (`0` CUDA initialized). Truthfully logged in Report Launch Ledger row #2.
- **Completed `b2a` & `b2b` runs**:
  - `governance/guard_status.json`: `b2a` `exit_code=0`, `473.45 s` (`473.447 s`), `post_hard_overrun_sec=0.0`, `consumed_progress_max=359.9959 s`; `b2b` `exit_code=0`, `470.60 s` (`470.598 s`), `post_hard_overrun_sec=0.0`, `consumed_progress_max=359.9959 s`.
  - `governance/leak_watchdog_status.json`: Both `status="clean"`, **`leaks_detected=0`**, `child_exit_code=0`, `r4_events=108,616` (`b2a`) / `105,649` (`b2b`).
  - `model/tmr_r3/terminal/manifest.json`: Both verified **`stop_gate_valid=True`**, `deadline_reached=True`, **`map_mutation_after_deadline=False`**, `iteration=7842` (`b2a`, matches `terminal_007842.pth`) and `7494` (`b2b`, matches `terminal_007494.pth`). **Zero post-replay offline training independently confirmed.**
  - Private `roscore`: Both `roscore_private.log` show clean `[master] killing on exit ... done`; `pgrep -af roscore` confirms `0` lingering `roscore` processes.

### 2.2 Laptop RTX 3060 6 GB Emulation & Erratum E1/E3 Verification
- `gpu_telemetry_summary.json` & `gpu_telemetry.jsonl` (`470` / `466` 1 Hz samples):
  - Both arms verified `active_throttle_mode="external_hw_lock"`, `power_limit_w=100.0 W`, `median = max graphics_clock_mhz = 1455.0 MHz`, `vram_cap.fraction=0.5` (`effective_allocator_limit_mib=6018.125`).
  - `nvidia-smi` VRAM min/med/peak: `b2a` = `891.0 / 2668.0 / 4240.0 MiB` (`< 4.5 GB`); `b2b` = `822.0 / 2872.5 / 4294.0 MiB` (`< 4.5 GB`), `0` OOM.
  - **E1 Closure**: `torch_cuda_peaks_mib` persisted directly in `gpu_telemetry_summary.json` and `sched_b2_eval_summary.json`: `b2a` **`1455.664 / 3450.0 MiB`**, `b2b` **`1390.719 / 3484.0 MiB`**. (`r4/resource_peaks.json` persisted with `events_sampled=0` and `null` peaks because `r4/events.jsonl` does not log `torch_alloc_mb` keys.)
- **E3 Closure**: `forgetting_per_frame.csv` explicitly includes `replays_after_leave_selected` (`1,905` on `b2a`; `1,802` on `b2b`), and `sched_b2_adapter` explicitly distinguishes `replay_updates_effective_total` (`1,898` on `b2a`; `1,796` on `b2b`).
- **R4 Integrity & RGB Gradient Attribution (`r4/integrity_service.json` & `eval_sched_b2/gradient_roster*.json`)**:
  - `b2a`: `r4/integrity_service.json` has `integrity.status="invalid"` with **3 errors exclusively on `:cloud:10437`** (`9b178f49d9af4a97ba7d7f1507f59eee:cloud:10437:duplicate dequeued`, plus 2x `invalid branch enqueued`). Raw `gradient_roster.json` has `ledger_closed=False` / `gradient_attribution_closed=False`, while `gradient_roster_rgb_verified_nvs_only.json` confirms `7,815/7,815` effective optimizer events, `248` unique cameras, `0` conflicts/missing/unresolved/chain/post-checkpoint errors, and identical `official_to_online` Sim3 (`scale=10.496032, n=13`).
  - `b2b`: `r4/integrity_service.json` has `integrity.status="invalid"` with **3 errors exclusively on `:cloud:10432`** (`c47a4c73b45544a7aac641e15cfb7d3e:cloud:10432:duplicate dequeued`, plus 2x `invalid branch enqueued`). Raw `gradient_roster.json` has `ledger_closed=False` / `gradient_attribution_closed=False`, while `gradient_roster_rgb_verified_nvs_only.json` confirms `7,469/7,469` effective optimizer events, `248` unique cameras, `0` conflicts/missing/unresolved/chain/post-checkpoint errors, and identical `official_to_online` Sim3 (`scale=10.496032, n=13`).

### 2.3 Exact Quantitative Cross-Check Against Report §4 (`B0` vs `B1` vs `B2a` vs `B2b`)

| Metric (Independent Raw Re-computation) | `b0_r2` | `b1_r2` | `b2a` | `b2b` | Matches Report §4? |
| --- | ---: | ---: | ---: | ---: | :---: |
| Total iters / eff opt steps | `7,213 / 7,189` | `7,884 / 7,857` | `7,842 / 7,815` | `7,494 / 7,469` | Exact |
| Evicted zero-replay (`n=216`, `md5_mismatches=0`) | `112 (51.85%)` | `7 (3.24%)` | `7 (3.24%)` | `4 (1.85%)` | Exact |
| Terminal window `min / p10 / med` updates | `1 / 2.1 / 7.5` | `6 / 6.1 / 9.0` | `6 / 6.0 / 9.0` | `6 / 7.0 / 10.0` | Exact |
| Final 32-slot pool `min_uid` / `E(<72)/M(72-143)/L(>=144)` | `13` / `11/9/12` | `35` / `2/6/24` | `34` / `1/6/25` | `13` / `10/5/17` | Exact |
| Post-`4800` (`iteration >= 4800`) replays `E/M/L` | `327 / 277 / 102` | `201 / 495 / 256` | `178 / 504 / 267` | `267 / 349 / 215` | Exact |
| `fps_log` (`fps > 0`, `n=84`) med / P10 / mean (`iter/s`) | `16.30 / 13.86 / 17.17` | `16.30 / 13.46 / 18.77` | `16.30 / 14.06 / 18.67` | `15.20 / 13.20 / 17.84` | Exact |
| `nvidia-smi` VRAM med / peak (`MiB`) | `2631.5 / 4689.0` | `2517.0 / 4071.0` | `2668.0 / 4240.0` | `2872.5 / 4294.0` | Exact |
| `torch_cuda_peaks_mib` alloc / res (`MiB`) | `None` | `None` | `1455.7 / 3450.0` | `1390.7 / 3484.0` | Exact |
| `in23` PSNR mean / med (dB) | `14.724 / 16.375` | `14.451 / 15.461` | `14.413 / 15.360` | `14.522 / 16.010` | Exact |
| `in23` strict SSIM / LPIPS ↓ | `0.5945 / 0.5309` | `0.5558 / 0.5657` | `0.5565 / 0.5637` | `0.5734 / 0.5627` | Exact |
| `out105` PSNR mean / strict SSIM / LPIPS ↓ | `12.519 / 0.5771 / 0.5117` | `12.634 / 0.5628 / 0.5430` | `12.397 / 0.5549 / 0.5524` | `12.241 / 0.5585 / 0.5386` | Exact |
| `all128` PSNR mean / med (dB) | `12.915 / 12.450` | `12.960 / 12.723` | `12.759 / 12.421` | `12.651 / 12.514` | Exact |
| $\Delta_{\mathrm{forget}}$ mean / med / P90 (dB) ↓ | `-1.546 / -0.892 / +2.841` | `-1.170 / -1.053 / +3.556` | `-1.235 / -0.981 / +2.977` | `-1.297 / -0.851 / +2.445` | Exact |
| Positive (`>0`) / Severe (`>1.5 dB`) forgetting | `26.4% / 18.1%` | `22.2% / 17.1%` | `25.0% / 17.1%` | `22.2% / 16.2%` | Exact |
| `PSNR_final` `E/M/L` thirds (`n=72` each, dB) | `21.50 / 17.54 / 14.89` | `20.03 / 17.31 / 15.50` | `20.14 / 17.34 / 15.27` | `20.60 / 16.91 / 14.85` | Exact |

---

## 3. Errata & Non-Blocking Findings (Basis for `ACCEPT WITH ERRATA`)

1. **Erratum E2-R2 — Inherited `GS-A5` Cloud-Drain Race (`B2a` & `B2b`)**:
   - Disclosed accurately in Report §5.2. Both `B2a` (`:cloud:10437`) and `B2b` (`:cloud:10432`) exhibit the identical 3 non-RGB cloud shutdown-drain errors in `r4/integrity_service.json`, leaving raw `gradient_roster.json` unclosed (`ledger_closed=False`). All RGB gradient attribution checks (`7,815/7,815` and `7,469/7,469`, `248` cameras, `0` errors/leaks) and Sim3 (`scale=10.496032`, `n=13`) are clean. Acceptable for Stage 1 NVS-only evaluation; still required before claiming closed cloud+RGB attribution for TLS geometry.
2. **Erratum E4 — Repo-Wide `check_links.py` Exit 1 from Unrewritten Snapshot `plan_history_sched_b2_r2_before_20261126.md` & Minor Text Notes**:
   - **(a) Plan-history link rewrite omitted**: All 5 `SCHED-B2-R2` documents have `0` broken links, **but** `python3 research/tools/check_links.py` fails (`exit 1`, `links=8348 broken=214 new_broken=191`) because `research/archive/plan_history/plan_history_sched_b2_r2_before_20261126.md` kept root-relative links (`research/...`, `docs/...`, `dissertation/...`) instead of rewriting them with `../../../` (unlike `plan_history_sched_b2_close_20261126.md`). Rewritten at closure (`DEC-053`) alongside `plan_history_sched_b2_r2_close_20261126.md`.
   - **(b) Minor wording slip in Report §5.3**: Report §5.3 originally stated *"lost `-388` total steps vs `B1`"*; fixed at closure to clarify `-388` effective optimizer steps (`-390` total iterations) vs `B1`.
   - **(c) Dossier pre-closure status & `r4/resource_peaks.json`**: `research/experiments/active/SCHED-B2-R2/meta.md` closed and moved to `research/experiments/closed/SCHED-B2-R2/meta.md` at closure; `r4/resource_peaks.json` remains `events_sampled=0` (`null` peaks) because `r4/events.jsonl` lacks `torch_alloc_mb` keys, non-blocking because `gpu_laptop_emu.py` records authoritative `torch_cuda_peaks_mib`.
   - **(d) Sandbox check scope**: `scripts/sched_b2_test.py` (`6/6 PASS`) verified inside reviewer sandbox via `/usr/bin/python3`; `scripts/tests/test_sched_b1.py` requires `rospy` / conda env `/home/zcyf/anaconda3` outside sandbox mount.

---

## 4. Scientific Conclusion & `G14` Gate Determination

- **What `SCHED-B2-R2` proves**:
  1. **IS loss weighting (`B2a` vs `B1`)** was **not** the cause of the `in23` dip (`14.413` vs `14.451 dB`, `-0.038 dB`), and turning IS OFF hurt `out105` (`12.397` vs `12.634 dB`, `-0.237 dB`) and `all128` (`12.759` vs `12.960 dB`, `-0.201 dB`).
  2. **Dual-subpool spatial anchor reserve (`anchor_slots=24`, `B2b` vs `B2a`)** cleanly confirmed its structural & forgetting-tail mechanism: restored `final_pool min_uid = 13` (`E/M/L = 10/5/17` vs `1/6/25`), increased post-`4800` early replays (`178 -> 267`), achieved the **lowest evicted zero-replay rate (`1.85% = 4/216`)**, **lowest P90 $\Delta_{\mathrm{forget}}$ (`+2.445 dB`)**, and **lowest severe forgetting rate (`16.2%`)** of all 4 arms, and improved `in23` over both `B2a` and `B1` (`14.522 dB`, median `16.010 dB`, SSIM `0.5734`) with only `-6.75%` median `iter/s` delta vs `B0` (`<= 15%`) and `< 4.5 GB` peak VRAM.
- **Why Stage 1 `G14` remains OPEN**:
  - Primary DEC-014 NVS target **`in23 >= B0` (`14.724 dB`) NOT MET** (`B2b = 14.522 dB`, `-0.202 dB`; `out105 = 12.241` vs `12.519 dB`, `-0.278 dB`), `mean Δ_forget` (`-1.297 dB`) remains `+0.249 dB` higher than `B0` (`-1.546 dB`), and absolute median `iter/s` (`15.20` on `B2b`, `16.30` on `B0/B1/B2a`) stays `< 20` under the `100 W / 1455 MHz` lock.
  - **`G14` stays open** pending Planner/User prioritization across `SCHED-B2-R3` (`anchor_slots=24 + IS ON` / `u_floor` adjustment) or multi-module integration (`CRED-D2` / `DENS-G2`), followed by 3-seed (`G8`), TLS geometry, and M3DGR `D01` Stage 2.
