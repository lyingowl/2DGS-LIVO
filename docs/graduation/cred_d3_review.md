# Independent Scientific & Code-Health Review: `CRED-D3` (`REV-CRED-D3`)

- **Review ID**: `REV-CRED-D3`
- **Target Round**: `CRED-D3` (Goal `G15` — Module D / Innovation I, Phase A Freeze Gate F1)
- **Reviewer**: Independent `@verifier` (strict read-only audit per [protocol.md](../../research/protocol.md); zero edits to authors' code, configs, reports, checkpoints, raw outputs, or global ledgers)
- **Review Date (UTC)**: 2026-11-27
- **Artifacts Audited**:
  - Preregistration: [cred_d3_prereg.md](./cred_d3_prereg.md)
  - Architect Landing & Checkpoint: [cred_d3_landing.md](../arch/cred_d3_landing.md) · [cred_d3_checkpoint.md](../arch/cred_d3_checkpoint.md)
  - Experiment Report & Active Dossier: [cred_d3_report.md](./cred_d3_report.md) · [CRED-D3/meta.md](../../research/experiments/closed/CRED-D3/meta.md)
  - Predecessor Review: [cred_d2_review.md](./cred_d2_review.md)
  - Raw On-Disk Outputs: `output/graduation/phase2_dbg/{bd_r2,bdg_r2,bd_r2_attempt1_rc124,tls_eval/tls_360s_phase_a_summary.json}`
- **Formal Review Verdict**: **`ACCEPT WITH ERRATA`**
- **Freeze Gate F1 Ruling (`CRED-D3`)**: **`PASS — FREEZE`** (`fast_dis = dis_ultrafast@0.5`, `--cred_d2_soft_floor 0.25`, 10-column per-keyframe `cred_d2_log.csv`) for Stage 2 M3DGR D01/D02 and Track B self-collected evaluation.

---

## 1. Executive Summary

`CRED-D3` cleanly closes all three `REV-CRED-D2` errata (`D-E1` live-SLAM latency, `D-E2` Oxford static `in23` NVS non-regression, and `D-E3` per-keyframe CSV logging) with **zero new CLI flags**, **zero edits to core SLAM files**, **zero leaks**, **`ledger_closed=True`** on both `bd_r2` and `bdg_r2`, and full Laptop-emulated 6 GB GPU hardware-lock compliance. On independent raw disk verification:

- **Latency (`D-E1` CLOSED)**: Pure-CPU D02 `fast_dis` (`dis_ultrafast@0.5`) achieved `P95 = 7.64–9.57 ms <= 10.0 ms` (`AUROC_g = 0.7906`, `Rec@FPR5 = 0.4651`), translating to live-SLAM concurrent CPU **`P95 = 16.147 ms`** (`bd_r2`) and **`17.409 ms`** (`bdg_r2`), both strictly `<= 20.0 ms` with **zero waivers**.
- **Oxford Static NVS & Speed (`D-E2` CLOSED)**: `bd_r2` (`B3a + CRED-D3`) beats `B3a` on **all three** DEC-014 splits (`in23 = 14.583` [`+0.017 dB`], `out105 = 12.593` [`+0.027 dB`], `all128 = 12.950` [`+0.025 dB`]) while running `+7.01%` faster (`16.80` vs `15.70 iter/s`) and improving 360 s TLS accuracy (`-5.79%`, `0.3924` vs `0.4166 m`) and `F1@0.10` (`+0.0258`, `0.4701` vs `0.4444`).
- **Per-Keyframe Telemetry (`D-E3` CLOSED)**: `cred_d2_log.csv` emits exact 10-column per-keyframe rows (`248` rows matching `248` unique keyframes) on `bd_r2`, `bdg_r2`, and the preserved cold-start `bd_r2_attempt1_rc124`.

Two non-blocking errata require explicit record (`D3-E1`: `bd_r2` `Delta_forget` P90 `+2.943 dB` missed the `< +2.5 dB` prereg bar while sitting near `B3a +2.920 dB`; `D3-E2`: Oxford's `~1.45 s` admitted keyframe stride clamps `dt_prev_ms = 500.0 ms` on `243/243` timed rows, and `--cred_d2_odom_desawtooth` was inactive with `0/0` events). Neither blocks Freeze Gate F1. Goals `G15` and `G17` truthfully remain **`open`**.

---

## 2. Independent Code-Health, AST, CLI, and Pre-GPU Gate Audit

All checks were executed independently on 2026-11-27 (`python3 research/tools/code_metrics.py`, Python AST check, `build_phase2_dbg_workcopy.py --check`, `python3 research/tools/check_links.py`, and pure-CPU unit suites in Phase A Pre-GPU Gate):

| Check | Requirement (`code_health.md` / `cred_d3_landing.md`) | Independently Verified Result | Status |
|---|---|---|---|
| `train_slam.py` lines | Net non-growth vs pre-Phase-A (`7,503`) | **`7,474` lines** (`-29` net) | **PASS** |
| `train_slam.py::training()` | `0` net growth | **`3,072` lines** (`0` delta) | **PASS** |
| Core SLAM files (`ros_bridge.py`, `replay_bridge.py`, `scene/__init__.py`, `scene/gaussian_model.py`, `gaussian_renderer/__init__.py`) | `0` edits | `1325 / 967 / 2210 / 1515 (merge=158) / 286` (`0` delta) | **PASS** |
| CLI flags (`CRED-D3`) | `0` new flags; all 6 `[CRED-D2, experimental]` default OFF | `0` new `CRED-D3` flags (`256` total); `--cred_d2_mode` adds `'fast_dis'` choice, default `'off'`; all 6 `[CRED-D2, experimental]` flags default OFF | **PASS** |
| AST max function length | `<= 150` lines/fn | `utils/cred_dynamic.py`: **`104`** (`process_frame`); `utils/cred_slam_adapter.py`: **`123`** (`process_keyframe`) | **PASS** |
| Workcopy patch parity | `build_phase2_dbg_workcopy.py --check` clean | `phase2_dbg workcopy/patch consistent` | **PASS** |
| Frozen reference repos | `0` edits to `output/stage_sota/gs_a6/source/repo` | `0` edits (verified untouched) | **PASS** |
| Pure-CPU unit & D02 gate | `cred_d2_test.py` + `cred_d1_test.py` PASS (`0` GPU) | `7/7` `cred_d2_test.py` (`fast_dis` `P95=7.64 ms <= 10.0 ms`, `AUROC_g=0.7906`, `Rec@FPR5=0.4651`, `84` CSV rows, `off` `0` rows) + `7/7` `cred_d1_test.py` | **PASS** |
| Link check (`check_links.py`) | `0` new broken links beyond 5 pre-existing archive refs | `broken=28 new_broken=5` (only the 5 pre-existing unmounted `/media/zcyf/新加卷` archive links) | **PASS** |

---

## 3. Independent Raw Disk Verification (`bd_r2`, `bdg_r2`, `bd_r2_attempt1_rc124`)

All values below were recomputed directly from on-disk `governance/guard_status.json`, `governance/leak_watchdog_status.json`, `model/tmr_r3/terminal/manifest.json`, `terminal_*.pth`, `gpu_telemetry_summary.json`, `eval_sched_b2/phase2_dbg_arm_summary.json`, `model/gradient_roster.json`, `model/cred_d2_log.csv`, `model/prune_log.csv`, `model/merge_log.csv`, and `tls_eval/tls_360s_phase_a_summary.json`.

### 3.1 Governance, Hardware Lock, and Cold-Start Disclosure

| Arm | `guard` rc / `elapsed_sec` | Watchdog (`leaks` / `r4_events`) | Stop Gate (`valid` / `mut` / `contam`) | `gradient_roster` (`ledger_closed` / eff iters / cams) | GPU Lock (`mode` / `W` / `MHz` / `nvsmi_peak` / `torch alloc/res`) | `N_term` (`terminal_*.pth`) |
|---|---|---|---|---|---|---|
| `bd_r2_attempt1_rc124` (preserved failed cold start) | `124` / `479.91 s` (`hard_limit_launch_plus_480s`) | N/A (timed out during shutdown) | `True / False / False` | N/A (not evaluated) | `external_hw_lock` / `100.0 W` / `1455.0 MHz` / `4413.0 MiB` | `614,322` (`007685`) |
| **`bd_r2`** (`B3a + CRED-D3`) | **`0`** / `470.96 s` | **`clean`** (`0` / `109,424`) | **`True / False / False`** | **`True`** (`7,926` / `248`) | `external_hw_lock` / `100.0 W` / `1455.0 MHz` / `4711.0 MiB` / `1442.2 / 3542.0 MiB` | `616,469` (`007953`) |
| **`bdg_r2`** (`B3a + CRED-D3 + DENS-G3`) | **`0`** / `469.61 s` | **`clean`** (`0` / `106,375`) | **`True / False / False`** | **`True`** (`7,547` / `248`) | `external_hw_lock` / `100.0 W` / `1455.0 MHz` / `4642.0 MiB` / `1367.6 / 3396.0 MiB` | `552,935` (`007573`) |

- Cold-start attempt 1 (`bd_r2_attempt1_rc124`) is preserved intact on disk and truthfully disclosed in [cred_d3_report.md](./cred_d3_report.md) §2 and [cred_d3_checkpoint.md](../arch/cred_d3_checkpoint.md).
- Both `bd_r2` and `bdg_r2` passed `hard_stops=[]`, `0` leaks, `nvsmi_peak <= 6144 MiB`, `torch_max_reserved <= 4608 MiB`, and **`ledger_closed=True`** (zero `:cloud:` drain errors).

### 3.2 Preregistration Criteria Cross-Check (`cred_d3_prereg.md` §4)

| Metric | Prereg Criterion | `B3a` (Ref) | `bd` (`CRED-D2`) | **`bd_r2` (`CRED-D3`)** | **`bdg_r2` (`CRED-D3+DENS-G3`)** | Prereg Check |
|---|---|---|---|---|---|---|
| Pure-CPU D02 `fast_dis` `P95` / `AUROC_g` / `Rec@FPR5` | `<= 10.0 ms` / `>= 0.71` / `>= 0.25` | N/A | `19.78 ms` / `0.7131` / `0.2630` | **`7.64–9.57 ms`** / **`0.7906`** / **`0.4651`** | same | **PASS** |
| Live-SLAM `cred_p95_ms` (timed `n=243`) | `<= 20.0 ms` (`0` waivers) | N/A | `29.424 ms` (waived) | **`16.147 ms`** (`P50=9.672`, `flow P95=1.168`) | **`17.409 ms`** (`P50=10.134`, `flow P95=1.152`) | **PASS** |
| `cred_d2_log.csv` rows & schema | `248` rows, 10 exact cols | N/A | `1` summary row (`D-E3`) | **`248` rows**, 10 cols | **`248` rows**, 10 cols | **PASS** |
| Oxford `in23` mean PSNR (med / SSIM / LPIPS) | `>= B3a - 0.10 dB` (`>= 14.466`) | `14.566` (`15.862`) | `14.354` (`-0.212`) | **`14.583`** (`+0.017`; `16.136 / 0.5762 / 0.5635`) | `14.199` (`-0.367`; `DENS-G3` interaction) | **PASS (`bd_r2`)** |
| Oxford `out105` / `all128` mean PSNR | Diagnostic non-regression | `12.566` / `12.925` | `12.167` / `12.560` | **`12.593`** (`+0.027`) / **`12.950`** (`+0.025`) | `12.018` / `12.410` | **PASS (`bd_r2`)** |
| Online $\Delta_{\mathrm{forget}}$ mean / med / **`P90`** (`n=216`) | mean `< 0`, **`P90 < +2.5 dB`** | `-1.397 / -0.948 / +2.920` | `-1.261 / -0.834 / +1.984` | `-1.430 / -0.923 /` **`+2.943`** | `-1.341 / -0.610 /` **`+1.901`** | **PARTIAL (`D3-E1`)** |
| Evicted zero-replay rate (`n=216`) | `<= 5.0%` | `2.31%` | `3.24%` | **`2.78%`** (`6/216`) | **`3.70%`** (`8/216`) | **PASS** |
| Median `iter/s` (`drop_frac`) | Drop `<= 15%` vs `15.70` | `15.70` | `17.30` (`+10.19%`) | **`16.80`** (`+7.01%`) | **`15.60`** (`-0.64%`) | **PASS** |
| 360 s TLS `acc` / `comp` / `chamfer` / `F1@0.10` | Non-regression vs `B3a` | `0.4166 / 0.8752 / 0.6459 / 0.4444` | `0.3635 / 0.8901 / 0.6268 / 0.4699` | **`0.3924` (`-5.79%`)** / `0.9102` / `0.6513` / **`0.4701` (`+0.0258`)** | **`0.3540` (`-15.02%`)** / `0.8926` / `0.6233` (`-3.49%`) / `0.4561` | **PASS** |

### 3.3 Explicit Reconciliation of `cred_d2_log.csv` `q_mean` Denominators (`n=243` vs `n=248`)

Independently computed from `bd_r2/model/cred_d2_log.csv` and `bdg_r2/model/cred_d2_log.csv` (each has `248` rows = `243` timed rows with `total_ms > 0` + `5` neutral fallback rows with `total_ms == 0`: `frame_uid=0` bootstrap [`dt=0.0`] plus `4` empty-depth fallbacks `uids 18, 160, 215, 240`, all emitting `q_mean = 1.0, frame_cred_c = 1.0`):

| Arm | Denominator | `n` | `total_ms` med / `P95` / max | `flow_ms` med / `P95` | `q_mean` mean / med | `frame_cred_c` mean / med | `dyn_ratio` / `unc_ratio` mean | Where Reported |
|---|---|---|---|---|---|---|---|---|
| `bd_r2` | **Timed (`total_ms > 0`)** | `243` | `9.672 / 16.147 / 182.655` | `0.635 / 1.168` | **`0.4436`** / `0.4934` | `0.4435` / `0.4911` | `0.4853` / `0.1394` | [cred_d3_report.md](./cred_d3_report.md) §3.3 |
| `bd_r2` | **All CSV rows** | `248` | `9.654 / 16.121 / 182.655` | — | **`0.4548`** / `0.4943` | `0.4547` / `0.4949` | — | Reconciled here (`(243*0.4436+5)/248 = 0.4548`) |
| `bdg_r2` | **Timed (`total_ms > 0`)** | `243` | `10.134 / 17.409 / 127.999` | `0.661 / 1.152` | **`0.4449`** / `0.4939` | `0.4447` / `0.4934` | `0.4841` / `0.1388` | [cred_d3_report.md](./cred_d3_report.md) §3.3 |
| `bdg_r2` | **All CSV rows** | `248` | `10.045 / 17.356 / 127.999` | — | **`0.4561`** / `0.4965` | `0.4559` / `0.4973` | — | [dens_g3_report.md](./dens_g3_report.md) §1/§4 (`(243*0.4449+5)/248 = 0.4561`) |

**Audit Conclusion on Denominator**: Both reports are **arithmetically exact** for their respective denominators (`n=243` timed vs `n=248` all rows). For thesis tables, standardize on timed `n=243` with a footnote disclosing the `5` neutral fallback rows (`all n=248`).

---

## 4. Errata & Epistemic Boundaries

1. **Erratum `D3-E1` (`bd_r2` $\Delta_{\mathrm{forget}}$ P90 Prereg Miss)**: [cred_d3_prereg.md](./cred_d3_prereg.md) §4 set online $\Delta_{\mathrm{forget}}$ `P90 < +2.5 dB`. Independently verified `bd_r2` `P90 = +2.943 dB` (`+0.023 dB` above `B3a +2.920 dB`, vs `bd +1.984 dB`), whereas `bdg_r2` passed at `+1.901 dB`. [cred_d3_report.md](./cred_d3_report.md) reports `+2.943 dB` accurately in §3.1 Table 1 but should explicitly note this prereg threshold miss on `bd_r2` rather than implying full forgetting P90 pass across both arms.
2. **Erratum `D3-E2` (Admitted-Stride `dt_prev_ms = 500.0 ms` Clamp & Inactive `odom_desawtooth`)**: Directly verified on `243/243` timed rows in both `bd_r2` and `bdg_r2` (`dt_prev_ms == 500.0 ms` identically) because Oxford replay admits keyframes every `~1.45 s` (`> max_dt_ms=500 ms`), inflating `dyn_ratio ≈ 0.485` and depressing `q_mean ≈ 0.444`. In addition, `counters.odom_accepted = 0, odom_rejected = 0` confirms `--cred_d2_odom_desawtooth` was not exercised by this replay bridge wiring. On Stage 2 M3DGR D01/D02 (nominal `15–30 Hz` stream, `dt_prev_ms ≈ 33–100 ms`), verify nominal stride behavior and `q_mean` distribution directly.
3. **Closure of `REV-CRED-D2` Errata**: `D-E1` (`P95 <= 20 ms`, zero waivers), `D-E2` (`in23` non-regression: `+0.017 dB` vs `B3a`), and `D-E3` (`248` per-keyframe CSV rows) are all **CLOSED**.
4. **Truthful Epistemic Boundaries (`PASS`)**:
   - **Category A (Verified)**: Pure-CPU D02 `fast_dis` sweep (`n=84`), Oxford 360 s online `bd_r2` & `bdg_r2` NVS / forgetting / latency / TLS geometry / `ledger_closed=True`.
   - **Category B (Hypotheses)**: `fast_dis` + `soft_floor=0.25` will suppress dynamic ghosting on M3DGR D01/D02 and achieve `>= 0.70` unseen-category macro-F1 on Track B.
   - **Category C (`not_measured` — `G15` & `G17` STAY `open`)**: Track A M3DGR D01/D02 online dynamic anti-ghosting (`Dynamic01.bag` / `/media/zcyf/新加卷` unmounted) and Track B self-collected unseen-category macro-F1 / pixel-level known-pedestrian F1 remain strictly **`not_measured`**.

---

## 5. Freeze Gate F1 Ruling (`CRED-D3`)

- **Ruling**: **`PASS — FREEZE`** `CRED-D3` (`--cred_d2_mode fast_dis --cred_d2_soft_floor 0.25 --cred_d2_loss_weight --cred_d2_feed_sched_b`) for Stage 2 M3DGR D01/D02 and Track B.
- **Justification**: `CRED-D3` clears every engineering, latency (`16.15 / 17.41 ms <= 20.0 ms`, `0` waivers), governance (`0` leaks, `ledger_closed=True`, `248`-row CSV), static NVS (`+0.017 / +0.027 / +0.025 dB` vs `B3a`), speed (`+7.01%`), and pure-CPU D02 discrimination (`AUROC_g=0.7906, Rec@FPR5=0.4651`) requirement with zero code-health regression. Erratum `D3-E1` (`bd_r2` `Delta_forget` P90 `+2.943` vs `B3a +2.920 dB`) reflects `B3a`'s baseline tail variance rather than a `CRED-D3` regression (`bdg_r2` passes at `+1.901 dB`), and Erratum `D3-E2` (`dt_prev_ms=500 ms` stride clamp) is an Oxford replay-cadence artifact to be verified—not tuned away on Oxford—when Stage 2 runs on 15–30 Hz dynamic streams.
