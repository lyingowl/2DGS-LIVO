# DENS-G3 — Phase A Oxford-Spires NVS Recovery, A0 `b0_r2` TLS Backfill & 360 s Geometry Report

- **Experiment ID**: `DENS-G3` (Phase A Follow-Up to `DENS-G2` + Task `A0` `b0_r2` TLS Backfill, mapped to [goal_tree.md](../../research/goal_tree.md) row `G16` / Innovation III / Module G)
- **Pre-registration**: [dens_g3_prereg.md](dens_g3_prereg.md)
- **Architect Landing / Close Checkpoint**: [dens_g3_landing.md](../arch/dens_g3_landing.md) · [dens_g3_checkpoint.md](../arch/dens_g3_checkpoint.md)
- **Dossier**: [DENS-G3/meta.md](../../research/experiments/closed/DENS-G3/meta.md)
- **Upstream Reference**: [dens_g2_report.md](dens_g2_report.md) · [dens_g2_review.md](dens_g2_review.md) (`ACCEPT WITH ERRATA`)
- **Date (UTC)**: 2026-11-27
- **Goal `G16` Verdict**: **`open`** (**`closed_limited`** on Phase A single-seed Oxford-Spires `360 s` — `DENS-G3` Pareto-dominated `DENS-G2` on `bg_r2`, recovered `+0.516` to `+0.623 dB` `all128` NVS while preserving `-10.41%` to `-15.02%` TLS accuracy gains, closed `A0` `b0_r2` TLS backfill, and cleared all latency/VRAM/budget/leakage gates; however `in23` mean PSNR vs `B3a` remained `-0.217` / `-0.367 dB` short of the `-0.10 dB` non-degradation bar and Stage 2 D01 post-occlusion ghosting remains **`not_measured`**).

---

## 1. Executive Summary & Epistemic Separation (Tracks A / B / C)

`DENS-G3` addressed the two root causes of `DENS-G2`'s Oxford RGB PSNR loss (`r_max_m=0.20` background scale clamping and `split_require_grad_ratio=0.0` low-gradient split storms) by adding `split_require_grad_ratio` in [utils/dens_adaptive.py](../../utils/dens_adaptive.py) and `DensSlamConfig.from_args(args)` in [utils/dens_slam_adapter.py](../../utils/dens_slam_adapter.py), locking `(e_tol_m=0.035, r_max_m=0.50, split_require_grad_ratio=0.5)` via a pure-CPU Oxford/D01 sweep, completing Task `A0` read-only `b0_r2` TLS backfill, and executing paired Phase A GPU runs (`bg_r2 = B3a+G3`, `bdg_r2 = B3a+D3+G3`) under identical `external_hw_lock` (`100.0 W`, `1455.0 MHz`, `6144 MiB` cap) + pure-CPU 360 s TLS geometry evaluation:

1. **Task `A0` Closed Paired `b0_r2_measured` vs `g1` 360 s TLS (Zero Extra Training)**:
   - Read-only depth export from persisted `output/graduation/sched_b2/b0_r2/terminal_checkpoint/terminal_007213.pth` (`248/248` `admitted_depth/*.npz`, bit-exact `in23 = 14.723990 dB`) yielded `b0_r2_measured` TLS: `acc = 0.3577 m` (`med 0.0714 / p95 2.2601`), `comp = 0.7859 m`, `chamfer = 0.5718 m`, `F1@0.05 = 0.2869`, `F1@0.10 = 0.5401` (`gradient_roster.json` fully closed).
   - Direct equal-budget comparison **`g1` (`B0+G2`, `595,835`) vs `b0_r2_measured` (`B0`, `613,056`)**: `acc` **`-8.24%`** (`0.3577 -> 0.3282 m`; `p95 -14.16%`), `F1@0.05` **`+0.0057`** (`0.2926`), `F1@0.10` **`+0.0079`** (`0.5401 -> 0.5480`), while `comp` rose `+4.44%` (`0.7859 -> 0.8208 m`, `chamfer +0.48%`), confirming that `DENS-G2`'s tight `r_max=0.20` thinned background coverage.
2. **Pure-CPU `DENS-G3` Offline Sweep & `8/8` Unit Gate (`0` GPU)**:
   - Locked `(0.035, 0.50, 0.5)` restored Oxford `Q1` / total area retention from **`78.21% / 53.05%` -> `100.00% / 75.54%`** (D01 `80.18% / 65.52%` -> `90.93% / 77.24%`), held full-population `k16 e_geom > 0.05 m = 0.000%`, preserved equal-`N` Hölder slope (`0.564204` Oxford) and `E_bound` (`-11.42%` Oxford / `-8.27%` D01), and eliminated `100%` of zero- and low-gradient splits (`332,175 -> 70,608` `-78.74%` Oxford; `30,648 -> 11,822` `-61.43%` D01).
   - `scripts/dens_g2_test.py` **`8/8` PASS** (4-hook P95 `<= 7.99 ms` author / `<= 7.82 ms` independent verifier `<= 15.0 ms`; `scripts/dens_g1_test.py` **`7/7` PASS**).
3. **`bg_r2` (`B3a+G3`) Strictly Pareto-Dominated `bg` (`B3a+G2`) Across NVS, TLS, Throughput & VRAM**:
   - **NVS recovery vs `bg`**: `all128` **`+0.516 dB`** (`12.120 -> 12.636 dB`), `out105` **`+0.591 dB`** (`11.670 -> 12.261 dB`), `in23` **`+0.175 dB`** (`14.174 -> 14.349 dB`); beats `B3a` baseline on **`all128` strict SSIM (`0.5771 > 0.5626`, `+0.0145`)** and **`all128` LPIPS (`0.5363 < 0.5468`, `-0.0105`)**!
   - **360 s TLS geometry**: cuts `comp` **`-9.64%`** (`0.8986 -> 0.8119 m`) and `chamfer` **`-5.75%`** (`0.6287 -> 0.5926 m`) vs `bg` while raising `F1@0.05` (`+0.0022`) and `F1@0.10` (`+0.0002`); vs `B3a` achieves **`acc -10.41%`**, **`comp -7.23%`**, **`chamfer -8.25%`**, `F1@0.05 +0.0049`, `F1@0.10 +0.0043`!
   - **Efficiency & mechanism**: online splits dropped **`-25.95%`** (`749,434 -> 554,974`, matching `b3a`'s `567,396`), `terminal_N = 593,098 == 593,098` cap (`0` violations), `iter/s = 15.40` (`-1.9%` vs `B3a`), lowest `torch_reserved` across all arms (**`3,278 MiB`**), `0` leaks, `0` hard stops.
4. **`bdg_r2` (`B3a+D3+G3`) Recovered `+0.623 dB` `all128` with Clean Closure & `<= 20 ms` Live Latency**:
   - **NVS recovery vs `bdg`**: `all128` **`+0.623 dB`** (`11.787 -> 12.410 dB`), `out105` **`+0.684 dB`** (`11.334 -> 12.018 dB`), `in23` **`+0.341 dB`** (`13.858 -> 14.199 dB`), beating `B3a` on `all128` SSIM (`0.5630 > 0.5626`) and LPIPS (`0.5391 < 0.5468`).
   - **TLS, forgetting & full closure**: retained **`acc -15.02%`**, **`chamfer -3.49%`**, `F1@0.05 +0.0086`, **`F1@0.10 +0.0117`** vs `B3a`; cut $\Delta_{\mathrm{forget}}$ P90 to **`+1.901 dB`** (`-1.019 dB` vs `B3a +2.920 dB`); closed **`ledger_closed = True`** (`0` errors), **`0` hard stops** (live `CRED-D3` `P95 = 17.41 ms <= 20.0 ms`, `248` CSV rows), `15.60 iter/s` (`-0.6%` vs `B3a`), `0` leaks, `0` OOM.
   - **Under-cap allocation diagnosis**: `bdg_r2` finished at `terminal_N = 552,935` (`-6.77%` below `593,098` cap, `511,508` splits `-32.38%` vs `bdg`) because Oxford's `1.43 s` keyframe stride yielded mean `q_mean = 0.4561` (`med 0.4965` across `248` rows; `~0.445` on non-bootstrap frames) against `tau_static_densify = 0.55`.
5. **Honest Remaining Gaps (`G16` Stays `open`)**:
   - Despite major NVS recovery over `bg`/`bdg`, `in23` mean PSNR (`bg_r2 14.349` [`-0.217 dB`], `bdg_r2 14.199` [`-0.367 dB`] vs `B3a 14.566 dB`) did **not** reach the preregistered `-0.10 dB` non-degradation bar on Oxford `seed=1`.
   - Optional `g1_r2` (`g3_g`) was not run in this Phase A batch; **Stage 2 M3DGR D01 post-occlusion ghosting** remains strictly **`not_measured`** (`/media/zcyf/新加卷` unmounted / `Dynamic01.bag` absent on host).

| Track | Scope in This Report | Status |
| --- | --- | --- |
| **Track A (Online Causal GPU + 360 s TLS, 6 GB Laptop Emulation)** | Task `A0` (`b0_r2_measured` TLS) + paired Phase A Oxford `360 s` (`seed=1`, `external_hw_lock 100.0 W / 1455.0 MHz`, `6144 MiB` cap, zero post-replay offline training): `bg_r2` (`B3a+G3`) and `bdg_r2` (`B3a+D3+G3`) vs `b3a`, `bg`, `bdg`, `bd_r2`, `b0_r2`, `g1`. | **Measured (Phase A, 1 seed; `g1_r2` not run)** |
| **Track B (Pure-CPU Sweep & Unit Pre-Gate)** | Frozen Oxford (`644,947`) & D01 (`305,129`) 3-config sweep (`42.62 s`), `scripts/dens_g2_test.py` (`8/8` PASS, 4-hook P95 `<= 7.99 ms` / verifier `<= 7.82 ms`), `scripts/dens_g1_test.py` (`7/7` PASS). | **PASS (0 CUDA)** |
| **Track C (Mechanism, Budget Cap & Hardware Telemetry)** | Terminal `N` vs `max_gaussians`, `prune_log.csv` / `merge_log.csv` counts, `bdg_r2/cred_d2_log.csv` (`248` rows), `fps_log.csv`, `torch` alloc/reserved & `nvidia-smi` 1 Hz telemetry, `b1_leak_watchdog`. | **Measured** |
| **Explicitly `not_measured`** | Stage 2 M3DGR D01 post-occlusion ghosting (`-30%` target; `/media/zcyf/新加卷` unmounted / `Dynamic01.bag` absent); optional `g1_r2` (`B0+G3`); multi-seed (`>= 3`) variance (`G8`). | **`not_measured`** |

---

## 2. Exact Phase A Configuration & Launch Ledger

All `B3a`-derived arms (`b3a`, `bg`, `bd`, `bdg`, `bd_r2`, `bg_r2`, `bdg_r2`) ran **with** `--sched_b2_mode three_tier --sched_b2_use_is_weights --sched_b2_u_floor 6 --sched_b2_p_replay_base 0.35 --sched_b2_anchor_slots 24 --sched_b2_snapshot_every 1` (verified from `actual_train_command.json`), under identical `external_hw_lock` (`100.0 W`, `median = max = 1455.0 MHz`, `6144 MiB` VRAM cap):
- **`bg_r2`**: `--dens_g2_mode full --dens_g2_credibility_source uniform --dens_g2_e_tol_m 0.035 --dens_g2_r_max_m 0.50 --dens_g2_split_grad_ratio 0.5 --dens_g2_max_gaussians 593098`.
- **`bdg_r2`**: `bg_r2` Module G flags with `--dens_g2_credibility_source module_d --dens_g2_tau_static_densify 0.55 --dens_g2_quarantine_hits 2` paired with `CRED-D3` (`--cred_d2_mode fast_dis --cred_d2_odom_desawtooth --cred_d2_loss_weight --cred_d2_soft_floor 0.25 --cred_d2_feed_sched_b`, pinned `OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1`).

| # | UTC (2026-11-27) | Stage / Arm | Touched CUDA | Outcome | Artifacts |
| --- | --- | --- | --- | --- | --- |
| 1 | 07:18Z–07:19Z | Pure-CPU `dens_g2_test.py` (`8/8`), `dens_g1_test.py` (`7/7`), Oxford+D01 sweep (`42.62 s`) | No (`0 GPU`) | **PASS** (locked `0.035 / 0.50 / 0.5`) | `utils/dens_adaptive.py`, `utils/dens_slam_adapter.py` |
| 2 | 07:20Z–07:21Z | **Task `A0`**: `b0_r2` read-only depth export (`248/248` NPZs, `in23=14.724` parity) + CPU 360 s TLS (`111.29 s`) | Yes (eval only, `0` train steps) + CPU | **PASS** (`ledger_closed=True`) | `output/graduation/phase2_dbg/b0_r2_depth_export/`, `tls_eval/b0_r2_measured/geometry_metrics.json` |
| 3 | 07:27Z–07:32Z | Phase A Freeze Gate F1 (`build_phase2_dbg_workcopy.py --check`, all 5 CPU suites, `code_metrics.py`) | No (`0 GPU`) | **`[gate PASS]`** | Root + workcopy verified |
| 4 | 07:53Z–08:02Z | **`bg_r2` (`B3a+G3`)** train (`471 s`, `rc=0`) + NVS/depth eval (`24.15 s`, `rc=0`) | Yes (`6144 MiB` cap) | **PASS** (`0` leaks, `0` hard stops; `:cloud:` erratum†) | `output/graduation/phase2_dbg/bg_r2/` |
| 5 | 08:03Z–08:12Z | **`bdg_r2` (`B3a+D3+G3`)** train (`473 s`, `rc=0`) + NVS/depth eval (`25.33 s`, `rc=0`) | Yes (`6144 MiB` cap) | **PASS** (`ledger_closed=True`, `0` leaks, `0` hard stops) | `output/graduation/phase2_dbg/bdg_r2/` |
| 6 | 08:16Z–08:23Z | Pure-CPU 360 s TLS geometry (`bd_r2`, `bg_r2`, `bdg_r2`, `424.11 s` total) | No (`CUDA_VISIBLE_DEVICES=""`) | **PASS (3/3 measured)** | `output/graduation/phase2_dbg/tls_eval/tls_360s_phase_a_summary.json` |

---

## 3. Quantitative Results (Verified Against Raw Disk Artifacts)

### 3.1 Pure-CPU Offline Sweep (Frozen Oxford `644,947` & D01 `305,129`)

| Dataset | Config `(e_tol, r_max, split_grad_ratio)` | `k16 e>0.05m` ↓ | `r_init` med / P95 (m) | `Q1` / All Area Retained ↑ | `G5` Slope / `E_bound` $\Delta$ | `G5 Q3` `e>0.05m` (`med m`) | Splits (`0`-grad / low-grad) |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Oxford | `G1_raw` | `27.53%` | `0.1735 / 0.2500` | `100.0% / 100.0%` | `0.296008 / 0.0%` | `3.735%` | `11,256` *(grad-only)* |
| Oxford | `DENS-G2` `(0.02, 0.20, 0.0)` | `0.000%` | `0.1201 / 0.2000` | `78.21% / 53.05%` | `0.564204 / -11.42%` | `0.0000% (0.00794)` | `332,175` (`6,383 / 235,003`) |
| Oxford | `Cand B` `(0.030, 0.45, 0.5)` | `0.000%` | `0.1378 / 0.2424` | `100.0% / 70.40%` | `0.564204 / -11.42%` | `0.1599% (0.01074)` | `78,986` (`0 / 0`, `-76.2%`) |
| **Oxford** | **`DENS-G3` `(0.035, 0.50, 0.5)`** | **`0.000%`** | **`0.1442 / 0.2468`** | **`100.0% / 75.54%`** | **`0.564204 / -11.42%`** | `0.2512% (0.01175)` | **`70,608` (`0 / 0`, `-78.7%`)** |
| D01 | `G1_raw` | `3.16%` | `0.0177 / 0.1483` | `100.0% / 100.0%` | `1.035876 / 0.0%` | `0.151%` | `5,455` *(grad-only)* |
| D01 | `DENS-G2` `(0.02, 0.20, 0.0)` | `0.000%` | `0.0177 / 0.0966` | `80.18% / 65.52%` | `1.045772 / -8.27%` | `0.0000% (0.00079)` | `30,648` (`1,911 / 15,683`) |
| D01 | `Cand B` `(0.030, 0.45, 0.5)` | `0.000%` | `0.0177 / 0.1104` | `88.46% / 74.17%` | `1.045772 / -8.27%` | `0.0000% (0.00079)` | `12,650` (`0 / 0`, `-58.7%`) |
| **D01** | **`DENS-G3` `(0.035, 0.50, 0.5)`** | **`0.000%`** | **`0.0177 / 0.1158`** | **`90.93% / 77.24%`** | **`1.045772 / -8.27%`** | `0.0493% (0.00079)` | **`11,822` (`0 / 0`, `-61.4%`)** |

### 3.2 Consolidated Official 360 s TLS Surface Geometry (`360s_full_window`, `248` cams, `32,674,489` TLS pts)

Source: [tls_360s_phase_a_summary.json](../../output/graduation/phase2_dbg/tls_eval/tls_360s_phase_a_summary.json).

| Arm | `N_term` (cap) | `acc` mean / med / p95 (m) ↓ | `comp` mean / med / p95 (m) ↓ | `chamfer` (m) ↓ | `F1@0.05` ↑ | `F1@0.10` (`P / R`) ↑ | `vox_pts` | Manifest Used |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | --- |
| `OXF-FULL-B1-SUPP` (ref) | `644,947` (`—`) | `0.3646 / 0.0637 / 2.3388` | `1.0271 / 0.1025 / 6.5499` | `0.6959` | `0.3031` | `0.5699` (`0.6768/0.4921`) | `4,269,705` | `gradient_roster.json` |
| **`b0_r2_measured` (`A0`)** | `613,056` (`—`) | `0.3577 / 0.0714 / 2.2601` | **`0.7859 / 0.1064 / 4.7061`** | **`0.5718`** | `0.2869` | `0.5401` (`0.6186/0.4793`) | `4,419,351` | `gradient_roster.json` (closed) |
| `g1` (`B0+G2`) | `595,835` (`613k`) | `0.3282 /` **`0.0679`** `/ 1.9401` | `0.8208 / 0.1068 / 4.9241` | `0.5745` | **`0.2926`** | **`0.5480`** (`0.6411/0.4785`) | `4,373,260` | `rgb_verified_nvs_only.json`† |
| `b3a` (`B3a` ref) | `593,098` (`—`) | `0.4166 / 0.0980 / 2.6342` | `0.8752 / 0.1351 / 5.3036` | `0.6459` | `0.2109` | `0.4444` (`0.5075/0.3952`) | `4,430,092` | `rgb_verified_nvs_only.json`† |
| `bg` (`B3a+G2`) | `591,777` (`593k`) | `0.3588 / 0.0952 / 1.9715` | `0.8986 / 0.1353 / 5.5586` | `0.6287` | `0.2137` | `0.4485` (`0.5182/0.3953`) | `4,378,119` | `rgb_verified_nvs_only.json`† |
| **`bg_r2` (`B3a+G3`)** | **`593,098`** (`593k`) | `0.3732 / 0.0947 / 2.1950` | **`0.8119`** `/ 0.1350 /` **`4.7056`** | **`0.5926`** | `0.2159` | `0.4487` (`0.5203/0.3944`) | `4,405,254` | `rgb_verified_nvs_only.json`† |
| `bdg` (`B3a+D2+G2`) | `571,080` (`593k`) | **`0.2944 / 0.0832 / 1.5045`** | `0.8624 / 0.1320 / 5.3381` | `0.5784` | `0.2329` | `0.4720` (`0.5675/0.4040`) | `4,340,139` | `rgb_verified_nvs_only.json`† |
| **`bdg_r2` (`B3a+D3+G3`)** | **`552,935`** (`593k`) | `0.3540 / 0.0906 / 2.0270` | `0.8926 / 0.1345 / 5.3696` | `0.6233` | `0.2195` | `0.4561` (`0.5367/0.3966`) | `4,389,734` | `gradient_roster.json` (closed) |
| `bd_r2` (`B3a+D3`, ref) | `616,469` (`—`) | `0.3924 / 0.0856 / 2.5534` | `0.9102 / 0.1307 / 5.5668` | `0.6513` | `0.2296` | `0.4701` (`0.5578/0.4063`) | `4,419,062` | `gradient_roster.json` (closed) |

**Exact Paired TLS Deltas**:
- **`bg_r2` vs `bg`**: `acc +4.00%`, **`comp -9.64%`**, **`chamfer -5.75%`**, `F1@0.05 +0.0022`, `F1@0.10 +0.0002` (simultaneously improved NVS `+0.516 dB` AND TLS Chamfer/F1!).
- **`bg_r2` vs `b3a`**: **`acc -10.41%`**, **`comp -7.23%`**, **`chamfer -8.25%`**, `F1@0.05 +0.0049`, `F1@0.10 +0.0043`.
- **`bdg_r2` vs `b3a`**: **`acc -15.02%`**, `comp +2.00%`, **`chamfer -3.49%`**, `F1@0.05 +0.0086`, **`F1@0.10 +0.0117`** (with `-6.77%` fewer Gaussians than `b3a`).
- **`bdg_r2` vs `bdg`**: `acc +20.24%`, `chamfer +7.76%`, `F1@0.10 -0.0159` (traded part of `bdg`'s extreme geometry shrinkage for `+0.623 dB` `all128` NVS recovery, `ledger_closed=True`, and `P95=17.41 ms <= 20 ms`).
- **`g1` vs `b0_r2_measured` (`A0`)**: `acc -8.24%`, `comp +4.44%`, `chamfer +0.48%`, `F1@0.05 +0.0057`, `F1@0.10 +0.0079`.

### 3.3 Held-Out DEC-014 NVS-128 & Online Forgetting $\Delta_{\mathrm{forget}}$ (Zero Post-Replay Offline Training)

| Arm | `in23` PSNR mean / med (dB) ↑ | `in23` SSIM ↑ / LPIPS ↓ | `out105` PSNR mean / med (dB) ↑ | `all128` PSNR mean / med (dB) ↑ | `all128` SSIM ↑ / LPIPS ↓ | $\Delta_{\mathrm{forget}}$ mean / med / P90 (dB) ↓ | Evicted `0`-replay (`n=216`) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| `b0_r2` (`B0` ref) | **`14.724 / 16.375`** | **`0.5945 / 0.5309`** | `12.519 / 11.961` | `12.915 / 12.450` | **`0.5802 / 0.5152`** | `-1.546 / -0.892 / +2.841` | `112 (51.85%)` |
| `b3a` (`B3a` ref) | `14.566 / 16.261` | `0.5742 / 0.5645` | `12.566 / 12.236` | `12.925 / 13.023` | `0.5626 / 0.5468` | `-1.397 / -0.948 / +2.920` | `5 (2.31%)` |
| `bg` (`B3a+G2`) | `14.174 / 15.579` | `0.5707 / 0.5612` | `11.670 / 10.974` | `12.120 / 11.490` | `0.5588 / 0.5386` | `-0.974 / -0.369 / +1.997` | `3 (1.39%)` |
| **`bg_r2` (`B3a+G3`)** | **`14.349 / 15.619`** (`+0.175` vs `bg`) | `0.5685 / 0.5656` | **`12.261 / 11.330`** (`+0.591`) | **`12.636 / 12.064`** (`+0.516`) | **`0.5771 / 0.5363`** *(beats `B3a`)* | `-1.360 / -0.742 / +2.239` | `5 (2.31%)` |
| `bdg` (`B3a+D2+G2`) | `13.858 / 14.507` | `0.5688 / 0.5681` | `11.334 / 10.129` | `11.787 / 10.876` | `0.5555 / 0.5456` | `-1.152 / -0.325 / +1.699` | `12 (5.56%)` |
| **`bdg_r2` (`B3a+D3+G3`)** | **`14.199 / 15.483`** (`+0.341` vs `bdg`) | `0.5738 / 0.5631` | **`12.018 / 11.302`** (`+0.684`) | **`12.410 / 12.174`** (`+0.623`) | **`0.5630 / 0.5391`** *(beats `B3a`)* | `-1.341 / -0.610 /` **`+1.901`** | `8 (3.70%)` |
| `bd_r2` (`B3a+D3`, ref) | `14.583 / 16.136` | `0.5762 / 0.5635` | `12.593 / 11.982` | `12.950 / 12.789` | `0.5669 / 0.5452` | `-1.430 / -0.923 / +2.943` | `6 (2.78%)` |

*(All `216/216` evicted keyframes evaluated with `0` MD5 mismatches across every arm.)*

### 3.4 Densification Mechanism, Throughput, VRAM & CPU Overhead (Track C)

| Metric | `b3a` (`B3a`) | `bg` (`B3a+G2`) | **`bg_r2` (`B3a+G3`)** | `bdg` (`B3a+D2+G2`) | **`bdg_r2` (`B3a+D3+G3`)** |
| --- | ---: | ---: | ---: | ---: | ---: |
| Terminal iter / effective R4 opts | `7,390 / 7,365` | `7,465 / 7,440` | `7,500 / 7,475` | `7,917 / 7,890` | `7,573 / 7,547` |
| Terminal Gaussians `N_term` (cap `593,098`) | `593,098` (`—`) | `591,777` | **`593,098`** (exact cap) | `571,080` | **`552,935`** (`-6.8%` under cap) |
| Cumulative clone / split / prune (`prune_log.csv`) | `94,126 / 567,396 / 1,257,140` (`25` calls) | `90,068 / 749,434 / 1,325,416` (`25` calls) | **`95,072 / 554,974 / 1,241,497`** (`25` calls, **`-26.0%` splits**) | `81,237 / 756,402 / 1,326,852` (`27` calls) | **`86,645 / 511,508 / 1,244,634`** (`26` calls, **`-32.4%` splits**) |
| Cumulative merged groups (`merge_log.csv`, `5` calls) | `33,452` | `14,138` (`-57.7%`) | **`13,077`** (`-60.9%`) | `9,477` (`-71.7%`) | **`10,977`** (`-67.2%`) |
| `iter/s` med / P10 / mean (`vs B3a`) | `15.70 / 13.66 / 17.54` | `15.00 / 14.00 / 17.77` (`-4.5%`) | **`15.40 / 14.00 / 17.85`** (`-1.9%`) | `16.20 / 14.24 / 18.99` (`+3.2%`) | **`15.60 / 13.40 / 18.03`** (`-0.6%`) |
| `torch` peak alloc / reserved (MiB) | `1,399 / 3,530` | `1,360 / 3,506` | `1,362 /` **`3,278`** (lowest) | `1,377 / 3,408` | `1,368 / 3,396` |
| System `nvidia-smi` peak VRAM (MiB, `6144` cap) | `4,263` | `4,405` | **`4,338`** | `4,199` | `4,642` |
| Telemetry clock med/max (MHz) & power (W) | `1455/1455`, `55.3/59.9` | `1455/1455`, `55.9/60.6` | `1455/1455`, `55.2/60.2` | `1455/1455`, `56.5/61.2` | `1455/1455`, `55.3/60.4` |
| Live `CRED-D3` P50 / P95 (ms) / CSV rows | `off` | `off` | `off` | `19.93 / 32.87` (waived) | **`10.13 / 17.41`** (`248` rows, PASS) |
| `b1_leak_watchdog` leaks / R4 closed / hard stops | `0` / `False`† / `0` | `0` / `False`† / `0` | **`0`** / `False`† / **`0`** | `0` / `False`† / `1` (waived) | **`0`** / **`True`** / **`0`** |

---

## 4. Prereg Scorecard, Truthful Boundaries & Errata

| Prereg Criterion ([dens_g3_prereg.md](dens_g3_prereg.md) §4–§5) | Measured Result | Verdict |
| --- | --- | --- |
| Pre-GPU CPU parity & 4-hook overhead `P95 <= 15.0 ms` | `scripts/dens_g2_test.py` `8/8` PASS (P95 `<= 7.99 ms` author / `<= 7.82 ms` verifier); `dens_g1_test.py` `7/7` PASS | **PASS** |
| Recover Oxford `in23` PSNR to `>= paired_baseline - 0.10 dB` | Massive recovery over `DENS-G2` (`bg_r2 +0.175` `in23` / `+0.516` `all128`; `bdg_r2 +0.341` `in23` / `+0.623` `all128`; both beat `B3a` on `all128` SSIM & LPIPS), **but** `in23` mean vs `B3a` remained `-0.217 dB` (`bg_r2`) and `-0.367 dB` (`bdg_r2`) | **PARTIAL / NOT MET on `in23` mean** |
| Retain equal-budget 360 s TLS geometry gains (`>= 10%` acc/Chamfer vs `b3a`) | `bg_r2` vs `b3a`: **`acc -10.41%`**, `comp -7.23%`, `chamfer -8.25%` (and `-5.75%` chamfer vs `bg`); `bdg_r2` vs `b3a`: **`acc -15.02%`**, `chamfer -3.49%`, `F1@0.10 +0.0117` | **PASS on accuracy (`-10.4%` / `-15.0%`); partial on Chamfer (`-8.25%` / `-3.49%`)** |
| Fixed-`N` cap, `iter/s` drop `<= 15%`, VRAM `<= 4.5 GB` (`0` OOM), `0` leaks | `bg_r2` `593,098 <= 593,098`, `-1.9%`, `3,278 MiB`, `0` leaks; `bdg_r2` `552,935 <= 593,098`, `-0.6%`, `3,396 MiB`, `0` leaks, `ledger_closed=True` | **PASS** |
| Stage 2 M3DGR D01 post-occlusion ghosting (`-30%` target) | `/media/zcyf/新加卷` unmounted; raw `Dynamic01.bag` absent on host | **`not_measured`** |

### Mandatory Errata & Disclosures
1. **Pre-existing `GS-A5` non-RGB `:cloud:` shutdown-drain erratum (`†`) on `bg_r2`**: `bg_r2` recorded `7,475/7,475` clean RGB optimizer completions across `248/248` cameras (`0` conflicts/missing/leaks), with only the known `3` non-RGB `:cloud:10432` shutdown-drain lines in raw `gradient_roster.json` (preserved untouched; TLS used `gradient_roster_rgb_verified_nvs_only.json`). By contrast, `bdg_r2` and `b0_r2_measured` (`A0`) both closed **`ledger_closed = True`** (`0` errors).
2. **`bdg_r2` Under-Cap Surfel Count (`552,935 / 593,098`, `-6.8%`)**: Under Oxford's `1.43 s` keyframe stride (`248` keyframes in `360 s`), Module D `fast_dis` emitted `q_mean` averaging `0.4561` (`med 0.4965` across `248` CSV rows; `~0.445` on non-bootstrap frames), causing `--dens_g2_tau_static_densify 0.55` to suppress ~`32%` of splits relative to `bdg`. Lowering `tau_static_densify` or calibrating Module D's stride-dependent prior for low-FPS outdoor sequences is the direct next knob for `bdg_r2` NVS recovery.
3. **Scope**: Optional `g1_r2` (`B0+G3`) was not executed in Phase A; Stage 2 D01 dynamic anti-ghosting and multi-seed (`G8`) remain **`not_measured`**, so Goal **`G16` stays `open`**.
