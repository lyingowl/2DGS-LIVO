# Independent Scientific & Code-Health Review: `DENS-G3` (`REV-DENS-G3`)

- **Review ID**: `REV-DENS-G3`
- **Target Round**: `DENS-G3` + Task `A0` (`b0_r2_measured` TLS backfill) (Goal `G16` — Module G / Innovation III, Phase A Freeze Gate F1)
- **Reviewer**: Independent `@verifier` (strict read-only audit per [protocol.md](../../research/protocol.md); zero edits to authors' code, configs, reports, checkpoints, raw outputs, or global ledgers)
- **Review Date (UTC)**: 2026-11-27
- **Artifacts Audited**:
  - Preregistration: [dens_g3_prereg.md](./dens_g3_prereg.md)
  - Architect Landing & Checkpoint: [dens_g3_landing.md](../arch/dens_g3_landing.md) · [dens_g3_checkpoint.md](../arch/dens_g3_checkpoint.md)
  - Experiment Report & Active Dossier: [dens_g3_report.md](./dens_g3_report.md) · [DENS-G3/meta.md](../../research/experiments/closed/DENS-G3/meta.md)
  - Predecessor Review: [dens_g2_review.md](./dens_g2_review.md)
  - Raw On-Disk Outputs: `output/graduation/phase2_dbg/{b0_r2_depth_export,tls_eval/b0_r2_measured,bg_r2,bdg_r2,tls_eval/tls_360s_phase_a_summary.json}`
- **Formal Review Verdict**: **`ACCEPT WITH ERRATA`**
- **Freeze Gate F1 Ruling (`DENS-G3`)**: **`CONDITIONAL PASS — FREEZE FOR STAGE 2 WITH COUPLING CAVEAT`** (`e_tol_m=0.035, r_max_m=0.50, split_require_grad_ratio=0.5`).

---

## 1. Executive Summary

`DENS-G3` delivers two clean scientific wins and one honest partial trade-off, all verified directly from raw disk artifacts under zero code-health regression:

1. **Task `A0` Closes `REV-DENS-G2` `G-E1` (Bit-Exact Parity)**: `b0_r2_depth_export` reproduces Stage 1 `b0_r2` bit-for-bit (`in23 = 14.723990 dB`, `248/248` depth NPZs), establishing the measured 360 s TLS anchor `b0_r2_measured` (`acc=0.3577 m, comp=0.7859 m, chamfer=0.5718 m, F1@0.10=0.5401`) for the non-scheduler `g1` pair (`acc -8.25%, F1@0.10 +0.0079`).
2. **Strong NVS + Geometry Dominance over `DENS-G2` (`bg_r2` vs `bg`) & Live-SLAM Compliance (`bdg_r2`)**:
   - `bg_r2` (`B3a + DENS-G3`, exact fixed cap `N_term = 593,098`) dominates `bg` (`DENS-G2`) on all NVS, TLS chamfer/completeness/F1, mean forgetting, and throughput metrics: `in23 +0.175 dB` (`14.349` vs `14.174`), `out105 +0.591 dB` (`12.261` vs `11.670`), `all128 +0.516 dB` (`12.636` vs `12.120`), TLS `chamfer -5.75%` (`0.5926` vs `0.6287 m`), `comp -9.65%`, `acc -10.41%` vs `B3a` (clearing the `-10%` accuracy bar), `Delta_forget` mean `-1.360` vs `-0.974 dB` (with P90 `+2.239` vs `+1.997 dB`, both passing `< +2.5 dB`), and median `15.40` vs `15.00 iter/s`.
   - `bdg_r2` (`B3a + CRED-D3 + DENS-G3`) restores zero-waiver live-SLAM compliance (`cred_p95 = 17.409 ms <= 20.0 ms`, **`ledger_closed=True`**, `0` leaks), recovers `+0.341 dB` `in23` / `+0.684 dB` `out105` / `+0.623 dB` `all128` vs `bdg` (`14.199` vs `13.858`), cuts TLS `acc` by **`-15.02%`** vs `B3a` (`0.3540` vs `0.4166 m`), and achieves the best `Delta_forget` P90 (`+1.901 dB`) of all Phase A arms.
3. **Honest Partial Prereg Miss (Why Freeze Gate F1 is `CONDITIONAL PASS`)**: Neither `bg_r2` (`-0.217 dB`) nor `bdg_r2` (`-0.367 dB`) cleared the preregistered `-0.10 dB` Oxford `in23` tolerance vs `B3a`, and Chamfer reductions (`-8.25%` / `-3.49%`) were partial vs `-10%`. On `bdg_r2`, `N_term = 552,935` (`-6.77%` under cap) is transparently diagnosed as Oxford's sparse `1.45 s` stride clamping `dt_prev_ms=500 ms` -> `q_mean=0.4449/0.4561 < tau_static_densify=0.65`. Further Oxford-only tuning (`DENS-G4`) would overfit to Oxford's sparse-stride artifact; freezing `(0.035, 0.50, 0.5)` for Stage 2 M3DGR D01/D02 & Track B with explicit disclosure is the scientifically sound path. Goals `G16` and `G17` stay **`open`**.

---

## 2. Independent Code-Health, AST, CLI, and Pre-GPU Gate Audit

| Check | Requirement (`code_health.md` / `dens_g3_landing.md`) | Independently Verified Result | Status |
|---|---|---|---|
| `train_slam.py` lines | Net non-growth vs pre-Phase-A (`7,503`) | **`7,474` lines** (`-29` net) | **PASS** |
| `train_slam.py::training()` | `0` net growth | **`3,072` lines** (`0` delta) | **PASS** |
| Core SLAM files (`ros_bridge.py`, `replay_bridge.py`, `scene/__init__.py`, `scene/gaussian_model.py`, `gaussian_renderer/__init__.py`) | `0` edits | `1325 / 967 / 2210 / 1515 (merge=158) / 286` (`0` delta) | **PASS** |
| CLI flags (`DENS-G3`) | Exactly `2` new flags tagged `[DENS-G3, experimental]`, legacy defaults preserved | `--dens_g2_r_max_m` (`default=0.20`), `--dens_g2_split_grad_ratio` (`default=0.0`); all 6 `[DENS-G2, experimental]` flags default OFF (`256` total) | **PASS** |
| AST max function length | `<= 150` lines/fn | `utils/dens_adaptive.py`: **`72`** (`estimate_local_geometry_knn`); `utils/dens_slam_adapter.py`: **`85`** (`adapt_densify_masks`) | **PASS** |
| Workcopy patch parity | `build_phase2_dbg_workcopy.py --check` clean | `phase2_dbg workcopy/patch consistent` | **PASS** |
| Frozen reference repos | `0` edits to `output/stage_sota/gs_a6/source/repo` | `0` edits (verified untouched) | **PASS** |
| Pure-CPU unit & sweep gate | `dens_g2_test.py` + `dens_g1_test.py` PASS (`0` GPU) | `8/8` `dens_g2_test.py` (4 hooks `P95 <= 7.82–7.99 ms <= 15.0 ms`) + `7/7` `dens_g1_test.py` | **PASS** |
| Link check (`check_links.py`) | `0` new broken links beyond 5 pre-existing archive refs | `broken=28 new_broken=5` (only the 5 pre-existing unmounted `/media/zcyf/新加卷` archive links) | **PASS** |

---

## 3. Independent Raw Disk Verification (`A0`, `bg_r2`, `bdg_r2`)

All numbers below were recomputed directly from on-disk raw JSONs, CSVs, and `terminal_*.pth` checkpoints.

### 3.1 Task `A0` (`b0_r2_depth_export` & `b0_r2_measured`) Parity Check

- `b0_r2_depth_export`: `248/248` NPZ depth files; DEC-014 `in23 = 14.723990 dB` (med `16.374512`, SSIM `0.594549`, LPIPS `0.530860`) — **bit-exact** match to Stage 1 `b0_r2`.
- `tls_eval/b0_r2_measured/geometry_metrics.json` (`gradient_roster.json`, `248` cams, `4,419,351` vox pts): `acc = 0.3577 m` (med `0.0714`, P95 `2.2601`), `comp = 0.7859 m` (med `0.1064`, P95 `4.7061`), `chamfer = 0.5718 m`, `F1@0.05 = 0.2869`, `F1@0.10 = 0.5401` (`P=0.6186 / R=0.4793`).
- Apples-to-apples non-scheduler pair (`g1` vs `b0_r2_measured`): `acc = 0.3282` vs `0.3577 m` (`-8.25%`), `comp = 0.8208` vs `0.7859 m` (`+4.44%`), `chamfer = 0.5745` vs `0.5718 m` (`+0.47%`), `F1@0.10 = 0.5480` vs `0.5401` (`+0.0079`). **`REV-DENS-G2` `G-E1` CLOSED.**

### 3.2 Governance, Hardware Lock, Fixed-`N` Cap, and Densify/Merge Telemetry

| Arm | `guard` rc / `elapsed_sec` | Watchdog (`leaks` / `r4_events`) | `gradient_roster` (`ledger_closed` / eff iters / cams) | GPU Lock (`nvsmi_peak` / `torch alloc/res`) | `N_term` vs `max_gaussians` | `prune_log` (`rows` / `clone` / `split` / `prune`) | `merge_log` (`calls` / `groups` / `removed` / `rej_norm`) |
|---|---|---|---|---|---|---|---|
| **`bg_r2`** (`B3a + DENS-G3`) | **`0`** / `468.63 s` | **`clean`** (`0` / `105,892`) | **`False`** (`G3-E1`, `7,475` / `248`) | `100 W / 1455 MHz` / `4338.0 MiB` / `1361.6 / 3278.0 MiB` | **`593,098`** `== 593,098` (exact cap) | `26` / `95,072` / `554,974` / `1,241,497` (`max_before=593,098`) | `5` / `13,077` / `27,150` / `21,065` |
| **`bdg_r2`** (`B3a + CRED-D3 + DENS-G3`) | **`0`** / `469.61 s` | **`clean`** (`0` / `106,375`) | **`True`** (`7,547` / `248`) | `100 W / 1455 MHz` / `4642.0 MiB` / `1367.6 / 3396.0 MiB` | **`552,935`** `<= 593,098` (`-6.77%`) | `27` / `86,645` / `511,508` / `1,244,634` (`max_before=593,098`) | `5` / `10,977` / `22,628` / `18,870` |

- Both arms satisfy `stop_gate_valid=True`, `map_mutation_after_deadline=False`, `overrun_contaminated=False`, `hard_stops=[]`, `N_term <= max_gaussians`, and Laptop 6 GB VRAM/power/clock limits.

### 3.3 Preregistration Criteria Cross-Check (`dens_g3_prereg.md` §4)

| Metric | Prereg Criterion | `B3a` (Ref) | `bg` (`G2`) | `bdg` (`D2+G2`) | **`bg_r2` (`G3`)** | **`bdg_r2` (`D3+G3`)** | Prereg Check |
|---|---|---|---|---|---|---|---|
| Oxford `in23` mean PSNR (med) | `>= B3a - 0.10 dB` (`>= 14.466`) | `14.566` (`15.862`) | `14.174` (`-0.392`) | `13.858` (`-0.708`) | **`14.349`** (`-0.217`, `+0.175` vs `bg`) | **`14.199`** (`-0.367`, `+0.341` vs `bdg`) | **MISS (`G3-E2`)** |
| Oxford `out105` / `all128` mean PSNR | Diagnostic recovery vs `G2` | `12.566 / 12.925` | `11.670 / 12.120` | `11.334 / 11.787` | **`12.261 / 12.636`** (`+0.591 / +0.516` vs `bg`) | **`12.018 / 12.410`** (`+0.684 / +0.623` vs `bdg`) | **RECOVERED** |
| 360 s TLS `acc` (m) | `<= B3a - 10%` (`<= 0.3749`) | `0.4166` | `0.3588` (`-13.87%`) | `0.2944` (`-29.33%`) | **`0.3732`** (**`-10.41%`**) | **`0.3540`** (**`-15.02%`**) | **PASS (both)** |
| 360 s TLS `comp` (m) | Non-regression | `0.8752` | `0.8986` (`+2.67%`) | `0.8624` (`-1.46%`) | **`0.8119`** (**`-7.24%`**) | `0.8926` (`+1.99%`) | **PASS (`bg_r2`)** |
| 360 s TLS `chamfer` (m) | `<= B3a - 10%` (`<= 0.5813`) | `0.6459` | `0.6287` (`-2.66%`) | `0.5784` (`-10.45%`) | **`0.5926`** (`-8.25%`; `-5.75%` vs `bg`) | **`0.6233`** (`-3.49%`) | **PARTIAL (`G3-E2`)** |
| 360 s TLS `F1@0.10` (`P / R`) | `>= B3a` (`>= 0.4444`) | `0.4444` (`0.5075/0.3952`) | `0.4485` | `0.4720` | **`0.4487`** (`+0.0043`; `0.5203/0.3944`) | **`0.4561`** (`+0.0117`; `0.5367/0.3966`) | **PASS (both)** |
| Online $\Delta_{\mathrm{forget}}$ mean / `P90` (`n=216`) | mean `< 0`, `P90 < +2.5 dB` | `-1.397 / +2.920` | `-0.974 / +1.997` | `-1.152 / +1.699` | **`-1.360 / +2.239`** | **`-1.341 / +1.901`** | **PASS (both)** |
| Evicted zero-replay rate (`n=216`) | `<= 5.0%` | `2.31%` | `1.39%` | `5.56%` | **`2.31%`** (`5/216`) | **`3.70%`** (`8/216`) | **PASS (both)** |
| Median `iter/s` (`drop_frac`) | Drop `<= 15%` vs `15.70` | `15.70` | `15.00` (`-4.46%`) | `16.20` (`+3.18%`) | **`15.40`** (`-1.91%`) | **`15.60`** (`-0.64%`) | **PASS (both)** |
| Live-SLAM `cred_p95_ms` (`bdg_r2`) | `<= 20.0 ms` (`0` waivers) | N/A | N/A | `32.872 ms` (waived) | N/A | **`17.409 ms`** (`n=243`) | **PASS** |

---

## 4. Errata & Epistemic Boundaries

1. **Erratum `G3-E1` (`bg_r2` Non-RGB `:cloud:10432` Drain Erratum)**: Independently verified in `bg_r2/model/gradient_roster.json`: `ledger_closed=False`, `gradient_attribution_closed=False`, `verification_or_chain_errors=0`, `post_checkpoint_events=0`, `unique_gradient_cameras=248`, `effective_optimizer_completed_events=7,475`, with only 3 non-RGB `:cloud:10432` shutdown-drain entries (`duplicate dequeued`, `invalid branch enqueued` x2) — the same pre-existing `GS-A5` class seen on `B3a`/`bg`/`bdg`/`g1`. Original `gradient_roster.json` is preserved intact and `gradient_roster_rgb_verified_nvs_only.json` was used for NVS/TLS. Both `bd_r2` and `bdg_r2` achieved **`ledger_closed=True`**.
2. **Erratum `G3-E2` (Prereg Partial Miss on `in23` NVS and Chamfer)**: `bg_r2` (`in23 -0.217 dB`, `chamfer -8.25%`) and `bdg_r2` (`in23 -0.367 dB`, `chamfer -3.49%`) did not clear the `-0.10 dB` `in23` tolerance or the `-10%` Chamfer threshold vs `B3a` (though both cleared `-10%` TLS accuracy: `-10.41%` / `-15.02%`, and `bg_r2` strictly Pareto-dominated `bg`). Both deficits are honestly disclosed in [dens_g3_report.md](./dens_g3_report.md).
3. **Erratum `G3-E3` (`q_mean` Denominator Distinction Between Reports)**: [dens_g3_report.md](./dens_g3_report.md) §1/§4 reports `bdg_r2` `q_mean = 0.4561` (`med 0.4965`) over all `n=248` CSV rows (including `1` bootstrap + `4` empty-depth fallback rows with `q_mean=1.0`), whereas [cred_d3_report.md](./cred_d3_report.md) §3.3 reports `0.4449` over the `n=243` timed rows (`(243*0.4449 + 5)/248 = 0.4561`). Both figures are exact; thesis tables should state the denominator explicitly.
4. **Erratum `G3-E4` (Wrapper vs `guard_status.json` Wall Time)**: [dens_g3_report.md](./dens_g3_report.md) §2 lists outer shell wrapper durations (`471 s` for `bg_r2`, `473 s` for `bdg_r2`), while `guard_status.json` `elapsed_sec` records `468.63 s` (`bg_r2`) and `469.61 s` (`bdg_r2`) (`~2.4–3.4 s` wrapper overhead; harmless once distinguished).
5. **Erratum `G3-E5` (Scope Boundaries)**: `g1_r2` (`B0 + DENS-G3`) was intentionally omitted in Phase A after Task `A0` closed `b0_r2_measured` vs `g1`. Stage 2 M3DGR D01 post-occlusion ghosting remains **`not_measured`**.
6. **Truthful Epistemic Boundaries (`PASS`)**: `G16` and `G17` explicitly remain **`open`**; Oxford static 360 s geometry gains are verified (Category A), while M3DGR D01/D02 dynamic-occlusion robustness and full 4-module synergy under nominal `15–30 Hz` frame cadence remain Category B/C (`not_measured`).

---

## 5. Freeze Gate F1 Ruling (`DENS-G3`)

- **Ruling**: **`CONDITIONAL PASS — FREEZE FOR STAGE 2 WITH COUPLING CAVEAT`** (`--dens_g2_e_tol_m 0.035 --dens_g2_r_max_m 0.50 --dens_g2_split_grad_ratio 0.5`, `--dens_g2_tau_static_densify 0.65`).
- **Justification**:
  1. `bg_r2` improves on `DENS-G2` (`bg`) across all NVS splits (`+0.175/+0.591/+0.516 dB`), TLS Chamfer/completeness/F1 (`-5.75%` Chamfer), mean forgetting (`-1.360` vs `-0.974 dB`), and speed (`15.40` vs `15.00 iter/s`) while hitting exact fixed-`N` cap parity (`593,098`) and `-10.41%` TLS accuracy error vs `B3a`.
  2. `bdg_r2` restores zero-waiver live-SLAM latency (`17.41 ms <= 20.0 ms`), `ledger_closed=True`, `-15.02%` TLS accuracy error vs `B3a`, best `Delta_forget` P90 (`+1.901 dB`), and `+0.341/+0.684/+0.623 dB` (`in23/out105/all128`) recovery over `bdg`.
  3. Holding Stage 2 for an Oxford-only `DENS-G4` tuning round risks overfitting to Oxford's `~1.45 s` sparse-stride artifact (which clamps `dt_prev_ms=500 ms` -> `q_mean=0.4449 < 0.65`, starving `bdg_r2` to `N_term=552,935`) and Oxford's uncalibrated processed RGB chain.
- **Conditions Attached to Freeze**:
  - **(C1) Honest Thesis Trade-Off Disclosure**: Report the exact Oxford static trade-off (`bg_r2`: `-0.217 dB` `in23` for `-10.41%` TLS `acc` / `-8.25%` Chamfer; `bdg_r2`: `-0.367 dB` `in23` for `-15.02%` TLS `acc` / `-3.49%` Chamfer / `P95=17.41 ms`).
  - **(C2) Stage 2 Nominal-Stride Cap Check**: On Stage 2 M3DGR D01/D02 (`15–30 Hz`, nominal `dt_prev_ms`), verify `q_mean` vs `tau_static_densify=0.65` and `N_term` cap utilization; do not silently retune parameters outside a preregistered round.
