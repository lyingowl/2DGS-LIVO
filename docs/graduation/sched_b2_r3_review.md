# Independent Scientific & Code-Health Review — `SCHED-B2-R3`

- **Reviewer ID**: `REV-SCHED-B2-R3` (independent read-only `research` subagent `b85c1ed8-97dc-47ec-9616-3b80281f1b72` per `research/protocol.md` §2)
- **Reviewed Experiment**: `SCHED-B2-R3` (`G14` / Module B — Innovation II, Phase 2 GPU Integration Round 1 Follow-Up 2)
- **Reviewed Artifacts**:
  - Governance & runners: [sched_b2_r3_prereg.md](sched_b2_r3_prereg.md), [sched_b2_r3_report.md](sched_b2_r3_report.md), [sched_b2_r3_checkpoint.md](../arch/sched_b2_r3_checkpoint.md), [SCHED-B2-R3/meta.md](../../research/experiments/closed/SCHED-B2-R3/meta.md), [prepare_sched_b2.py](../../cross_dataset/oxford_spires/sched_b2/prepare_sched_b2.py), [train_sched_b2.sh](../../cross_dataset/oxford_spires/sched_b2/train_sched_b2.sh), [eval_sched_b2.py](../../cross_dataset/oxford_spires/sched_b2/eval_sched_b2.py)
  - Raw runs cross-verified: `output/graduation/sched_b2_r3/{b3a,b3b}/`, `output/graduation/sched_b2/{b0_r2,b1_r2}/`, `output/graduation/sched_b2_r2/{b2a,b2b}/`
- **Date (UTC)**: 2026-11-26
- **Verdict**: **`ACCEPT WITH ERRATA`** *(zero blocking findings; zero re-runs required; all reported 6-arm metrics and 2×2 factorial decompositions verified bit-exact against raw artifacts)*
- **Stage 1 `G14` Prereg Gate (`in23 >= B0`)**: **STAYED OPEN (NOT PASSED)** — `Arm B3a` missed `in23 >= b0_r2 (14.724 dB)` by `-0.158 dB` (`14.566` vs `14.724 dB`, median `-0.114 dB`), and Stage 1 remains single-seed (`seed=1`) with TLS geometry and M3DGR `D01` `not_measured`. `G14` remains open pending multi-module (`CRED-D2` + `DENS-G2`) and 3-seed / TLS / `D01` evaluation, matching the report's honest conclusion.

---

## 1. Governance, Preregistration & Isolation Audit

| Check | Command / Source Inspected | Observed Result | Status |
| --- | --- | --- | --- |
| Code-health metrics | `python3 research/tools/code_metrics.py` | `train_slam.py=7345`, `training()=3100`, `flags=242` (`0` delta vs `SCHED-B2-R2`), `scene/__init__.py=2201`, `ros_bridge.py=1319`, `replay_bridge.py=967`, `scene/gaussian_model.py=1285`, `gaussian_renderer/__init__.py=286`, `scripts/ entries=386` (`tests=92`, `runners=19`), `utils modules=47`. Matches `docs/arch/sched_b2_r3_checkpoint.md` (`ok`). | **PASS** |
| Pure-CPU unit suite | `CUDA_VISIBLE_DEVICES="" python3 scripts/sched_b2_test.py` | `6/6 PASS` (`test_mode_off_bit_exact_parity`, `test_three_tier_adapter_and_is_weights`, `test_forgetting_pool_mode_no_double_draw`, `test_b0_leave_snapshot_parity`, `test_ast_and_cli_flags_health`, `test_dual_subpool_anchor_reserve`). | **PASS** |
| Workcopy parity | `python3 cross_dataset/oxford_spires/sched_b2/build_sched_b2_workcopy.py --check` | `sched_b2 workcopy/patch consistent` (exit `0`). | **PASS** |
| Frozen `A6` repo | `ls -la output/stage_sota/gs_a6/source/repo` & `git status -s` | Read-only permissions (`-r-xr-xr-x` / `dr-xr-xr-x`, mtimes Nov 6 or earlier); `0` modifications under `output/stage_sota/gs_a6/source/repo`. | **PASS** |
| Markdown link check | `python3 research/tools/check_links.py` | `links=8856 broken=28 new_broken=5`. All 5 `new_broken` are pre-existing archive links (`review_before_slim_20261114.md` & `plan_history_before_b6_slim.md` -> `../../../output/s6/...`, symlinked to unmounted `/media/zcyf/新加卷/.../s6`). **`0` broken links** in `SCHED-B2-R3` docs (`prereg`, `report`, `checkpoint`, `meta.md`) and `plan_history_sched_b2_r3_before_20261126.md`. | **PASS (w/ pre-existing unmounted `output/s6` refs)** |
| Prereg flag parity | `prepare_sched_b2.py`, `train_sched_b2.sh`, `b3a/b3b governance/actual_train_command.json` | `--arm b3a`: `--sched_b2_mode three_tier --sched_b2_use_is_weights --sched_b2_u_floor 6 --sched_b2_p_replay_base 0.35 --sched_b2_anchor_slots 24 --history_replay_capacity 32 --sched_b2_snapshot_every 1`; `--arm b3b`: identical except `--sched_b2_u_floor 4`. Exact match to `sched_b2_r3_prereg.md` §3. | **PASS** |
| Process / cleanup check | `pgrep -af '(^|/)(roscore\|train_slam\.py\|rosbag)'`, `roscore_private.log` | Private ephemeral loopback `roscore` cleanly killed on exit (`[rosout-1] killing on exit`, `[master] killing on exit`); `0` lingering `roscore`/`train_slam.py`/`rosbag` processes. | **PASS** |

---

## 2. Raw Artifact Cross-Verification (`B3a` & `B3b` Governance, Hardware Lock, R4 & Forgetting)

All runtime, stop-gate, hardware-lock, watchdog, R4 integrity, and forgetting invariants for `output/graduation/sched_b2_r3/{b3a,b3b}/` were verified directly from raw JSON/CSV/log files:

| Invariant / Artifact | `B3a` (`output/graduation/sched_b2_r3/b3a/`) | `B3b` (`output/graduation/sched_b2_r3/b3b/`) |
| --- | --- | --- |
| `governance/guard_status.json` | `state="child_exit"`, `exit_code=0`, `elapsed_sec=469.05`, `group_reaped=True`, `leader_reaped=True` | `state="child_exit"`, `exit_code=0`, `elapsed_sec=468.23`, `group_reaped=True`, `leader_reaped=True` |
| `governance/leak_watchdog_status.json` | `status="clean"`, `leaks_detected=0`, `watchdog_exit_code=0`, `child_exit_code=0` (`104,879` R4 events) | `status="clean"`, `leaks_detected=0`, `watchdog_exit_code=0`, `child_exit_code=0` |
| `model/tmr_r3/terminal/manifest.json` | `consumed_progress_max=359.996 s`, `iteration=7390`, `stop_gate_valid=True`, `map_mutation_after_deadline=False`, all `stop_gate.checks=True` | `consumed_progress_max=359.996 s`, `iteration=7380`, `stop_gate_valid=True`, `map_mutation_after_deadline=False`, all `stop_gate.checks=True` |
| Post-replay offline training | `0` (`--test_iterations 999999999`, `terminal_007390.pth` at stop-gate iter `7390`) | `0` (`--test_iterations 999999999`, `terminal_007380.pth` at stop-gate iter `7380`) |
| `gpu_telemetry_summary.json` | `active_throttle_mode="external_hw_lock"`, `power_limit_w=100.0`, `median/max graphics_clock_mhz=1455.0/1455.0`, `vram_cap.fraction=0.5`, `torch_cuda_peaks_mib={1399.35, 3530.0}` | `active_throttle_mode="external_hw_lock"`, `power_limit_w=100.0`, `median/max graphics_clock_mhz=1455.0/1455.0`, `vram_cap.fraction=0.5`, `torch_cuda_peaks_mib={1406.034, 3586.0}` |
| `r4/integrity_service.json` & `gradient_roster*.json` | `integrity.status="invalid"` (`3` `:cloud:10432` drain errors); raw `gradient_roster.json` preserved (`ledger_closed=False`); RGB attribution `7,365/7,365` across `248` cams (`0` missing/conflicts/chain errors/post-ckpt) clean in `gradient_roster_rgb_verified_nvs_only.json` | `integrity.status="partial"` (`errors=[]`); `gradient_roster.json`: `ledger_closed=True`, `gradient_attribution_closed=True`, `7,355/7,355` across `248` cams |
| `eval_sched_b2/references_360s.json` (`official_to_online`) | `scale=10.496032`, `n=13` | `scale=10.496032`, `n=13` |
| `eval_sched_b2/sched_b2_eval_summary.json` & `forgetting_per_frame.csv` | `216/216` snapshots, `0` MD5 mismatches, `0` missing keyframes, `eval_wall_sec=29.742` | `216/216` snapshots, `0` MD5 mismatches, `0` missing keyframes, `eval_wall_sec=26.966` |

---

## 3. Complete Six-Arm Raw-Artifact Verification Table

Every figure in `docs/graduation/sched_b2_r3_report.md` §4.1 was independently recomputed from raw files across all 6 arms (`output/graduation/sched_b2/{b0_r2,b1_r2}/`, `output/graduation/sched_b2_r2/{b2a,b2b}/`, `output/graduation/sched_b2_r3/{b3a,b3b}/`):

| Metric | `B0` (`b0_r2`) | `B1` (`b1_r2`) | `B2a` (`b2a`) | `B2b` (`b2b`) | `B3a` (`b3a`) | `B3b` (`b3b`) | Report Match |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | --- |
| Iters / eff opt steps | `7,213 / 7,189` | `7,884 / 7,857` | `7,842 / 7,815` | `7,494 / 7,469` | `7,390 / 7,365` | `7,380 / 7,355` | **EXACT** |
| Evicted zero-replay (`n=216`) | `112 (51.85%)` | `7 (3.24%)` | `7 (3.24%)` | `4 (1.85%)` | `5 (2.31%)` | `5 (2.31%)` | **EXACT** |
| Window `min / p10 / med` | `1 / 2.1 / 7.5` | `6 / 6.1 / 9.0` | `6 / 6.0 / 9.0` | `6 / 7.0 / 10.0` | `6 / 6.1 / 9.5` | `4 / 4.1 / 8.5` | **EXACT** |
| Final pool `min_uid` / `E/M/L` | `13` / `11/9/12` | `35` / `2/6/24` | `34` / `1/6/25` | `13` / `10/5/17` | `13` / `10/5/17` | `13` / `10/5/17` | **EXACT** |
| Post-`4800` replays `E/M/L` (`iter >= 4800`) | `327/277/102` | `201/495/256` | `178/504/267` | `267/349/215` | `257/337/200` | `248/331/208` | **EXACT** |
| `fps_log` med / P10 (`iter/s`) | `16.30 / 13.86` | `16.30 / 13.46` | `16.30 / 14.06` | `15.20 / 13.20` | `15.70 / 13.66` | `15.00 / 13.40` | **EXACT** |
| `nvidia-smi` VRAM med / peak (`MiB`) | `2631.5 / 4689.0` | `2517.0 / 4071.0` | `2668.0 / 4240.0` | `2872.5 / 4294.0` | `2786.0 / 4263.0` | `2827.0 / 4484.0` | **EXACT** |
| `torch` peaks alloc / res (`MiB`) | `None` (`unverified`) | `None` (`unverified`) | `1455.7 / 3450.0` | `1390.7 / 3484.0` | `1399.4 / 3530.0` | `1406.0 / 3586.0` | **EXACT** |
| `in23` PSNR mean / med (`dB`) | `14.724 / 16.375` | `14.451 / 15.461` | `14.413 / 15.360` | `14.522 / 16.010` | `14.566 / 16.261` | `14.509 / 16.078` | **EXACT** |
| `in23` SSIM / LPIPS ↓ | `0.5945 / 0.5309` | `0.5558 / 0.5657` | `0.5565 / 0.5637` | `0.5734 / 0.5627` | `0.5742 / 0.5645` | `0.5765 / 0.5632` | **EXACT** |
| `out105` PSNR mean / med (`dB`) | `12.519 / 11.961` | `12.634 / 11.766` | `12.397 / 11.726` | `12.241 / 11.617` | `12.566 / 12.236` | `12.371 / 11.659` | **EXACT** |
| `all128` PSNR mean / med (`dB`) | `12.915 / 12.450` | `12.960 / 12.723` | `12.759 / 12.421` | `12.651 / 12.514` | `12.925 / 13.023` | `12.755 / 12.541` | **EXACT** |
| $\Delta_{\mathrm{forget}}$ mean / med (`dB`) ↓ | `-1.546 / -0.892` | `-1.170 / -1.053` | `-1.235 / -0.981` | `-1.297 / -0.851` | `-1.397 / -0.948` | `-1.292 / -0.999` | **EXACT** |
| $\Delta_{\mathrm{forget}}$ P90 / sev(`>1.5`) ↓ | `+2.841 / 18.1%` | `+3.556 / 17.1%` | `+2.977 / 17.1%` | `+2.445 / 16.2%` | `+2.920 / 18.5%` | `+3.176 / 17.6%` | **EXACT** |
| `PSNR_final` `E/M/L` (`dB`) | `21.50/17.54/14.89` | `20.03/17.31/15.50` | `20.14/17.34/15.27` | `20.60/16.91/14.85` | `20.60/17.11/15.13` | `20.56/16.98/14.90` | **EXACT** |

Notes on derived comparisons in `sched_b2_r3_report.md` §0, §4.2, and §5:
- All 2×2 factorial contrasts (`IS` main effects `+0.237/+0.325 dB` `out105`, `+0.619 dB` `out105` med, `+0.201/+0.274 dB` `all128`, `+0.044 dB` `in23` at `anc=24`, `-0.100 dB` $\Delta_{\mathrm{forget}}$; `Anc` main effects `+56/+89` post-4800 early replays, `+0.115/+0.109 dB` `in23`, `-0.227/-0.062 dB` $\Delta_{\mathrm{forget}}$) and `u_floor=6->4` contrasts (`in23 -0.057`, `out105 -0.195`, `all128 -0.170`, $\Delta_{\mathrm{forget}} +0.105\text{ dB}$) match exact subtraction.
- `B3a` vs `B0` throughput delta (`(15.70 - 16.30) / 16.30 = -3.68%`) and peak `nvidia-smi` VRAM delta (`4263.0 - 4689.0 = -426 MiB`) match exactly.

---

## 4. Errata & Non-Blocking Findings

1. **Erratum E1 — `B3a` Pre-Existing `GS-A5` Cloud Shutdown-Drain Race (Non-Blocking, Disclosed in Report §3 & §5.1)**:
   - `output/graduation/sched_b2_r3/b3a/r4/integrity_service.json` recorded `integrity.status="invalid"` due to 3 non-RGB errors on terminal cloud occurrence `7824a8a2164f4fa8961090ffdd786d2e:cloud:10432` (`duplicate dequeued` + two `invalid branch enqueued`), leaving raw `gradient_roster.json` with `ledger_closed=False` and `gradient_attribution_closed=False`.
   - Verified directly from `gradient_roster.json` and `gradient_roster_rgb_verified_nvs_only.json`: all `7,365/7,365` RGB optimizer completions (`248` unique cameras, `0` missing/unresolved/conflicts/chain errors/post-checkpoint events) are clean, and `B3b` closed cleanly with `integrity.status="partial"` (`errors=[]`, `ledger_closed=True`).
2. **Erratum E2 — Prereg Criterion 3 Severe-Forgetting Sub-Clause (Non-Blocking Clarification)**:
   - `sched_b2_r3_prereg.md` §4 Criterion 3 required: *"Online $\Delta_{\mathrm{forget}}$ mean `<= 1.5 dB` and improved vs `B1 (-1.170 dB)` with reduced severe/P90 forgetting."*
   - `B3a` satisfied mean $\Delta_{\mathrm{forget}} = -1.397\text{ dB}$ (`<= 1.5 dB` and `-0.227 dB` better than `B1`) and reduced P90 forgetting (`+2.920` vs `+3.556 dB`), **but** severe forgetting (`> 1.5 dB`) was `18.5%` (`40/216`) vs `17.1%` (`37/216`) in `B1` (`+1.4 pp`, while `B2b` achieved `16.2%`). Report §4.1 presents `18.5%` transparently and §0 claims only best `three_tier` mean $\Delta_{\mathrm{forget}}$, so no numbers are overstated; this sub-clause is noted here for strict prereg traceability.
3. **Erratum E3 — `r4/resource_peaks.json` Fallback Empty (Known, Non-Blocking)**:
   - As in `SCHED-B2-R2`, `r4/resource_peaks.json` in both `B3a` and `B3b` has `events_sampled=0` (`None`) because `r4/events.jsonl` does not emit `torch_alloc_mb`; true allocator peaks are persisted cleanly via `utils/gpu_laptop_emu.py` in `gpu_telemetry_summary.json` (`torch_cuda_peaks_mib`) and `sched_b2_eval_summary.json`.
4. **Closure Housekeeping (Completed at `DEC-054`)**:
   - `research/experiments/active/SCHED-B2-R3/meta.md` moved to `research/experiments/closed/SCHED-B2-R3/meta.md` and global ledgers (`current_state.md`, `timeline.md`, `INDEX.md`, `decisions.md`, `goal_tree.md`, `handoff.md`, `plan.md`, `progress.md`, `review.md`) updated atomically.

---

## 5. Final Verdict & `G14` Gate Status

- **Verdict**: **`ACCEPT WITH ERRATA`**
- **Stage 1 `G14` Prereg Gate (`in23 >= B0`)**: **STAYED OPEN** — `B3a` is verified as the Pareto-best Module-B configuration across all 5 `three_tier` arms (`2.31%` zero-replay, `min_updates=6`, `out105 12.566 > B0 12.519 dB`, `all128 12.925 > B0 12.915 dB`, mean $\Delta_{\mathrm{forget}} = -1.397\text{ dB}$, `-3.68%` median `iter/s` delta, `-426 MiB` peak VRAM), yet `in23 = 14.566 dB` remains `-0.158 dB` below `B0` (`14.724 dB`), cleanly isolating the scheduling-only ceiling prior to **`CRED-D2` + `DENS-G2`** integration and final 3-seed / TLS / `D01` testing.
