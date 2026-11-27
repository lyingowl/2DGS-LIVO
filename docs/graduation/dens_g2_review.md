# Independent Scientific & Code-Health Review — `REV-DENS-G2`

- **Reviewed Experiment**: `DENS-G2` (Phase 2 GPU Integration Round 3, [goal_tree.md](../../research/goal_tree.md) row `G16` / Innovation III / Module G; 3-module `bdg` pilot feeds `G17`)
- **Reviewed Artifacts**:
  - Pre-registration: [dens_g2_prereg.md](dens_g2_prereg.md)
  - Architect Landing & Close Checkpoint: [dens_g2_landing.md](../arch/dens_g2_landing.md) · [dens_g2_checkpoint.md](../arch/dens_g2_checkpoint.md)
  - Stage 1 Report: [dens_g2_report.md](dens_g2_report.md)
  - Dossier: [DENS-G2/meta.md](../../research/experiments/closed/DENS-G2/meta.md)
  - Code & Suites: [utils/dens_slam_adapter.py](../../utils/dens_slam_adapter.py), [scene/gaussian_model.py](../../scene/gaussian_model.py), [train_slam.py](../../train_slam.py), [scripts/dens_g2_test.py](../../scripts/dens_g2_test.py), [build_phase2_dbg_workcopy.py](../../cross_dataset/oxford_spires/phase2_dbg/build_phase2_dbg_workcopy.py), [train_phase2_dbg.sh](../../cross_dataset/oxford_spires/phase2_dbg/train_phase2_dbg.sh)
  - Persisted Raw Runs & TLS Eval: `output/graduation/phase2_dbg/{g1,bg,bd,bdg}/`, `output/graduation/phase2_dbg/tls_eval/`, `output/graduation/sched_b2_r3/b3a/`, `output/graduation/sched_b2/b0_r2/`
- **Reviewer**: Independent Swarm Reviewer (`@verifier`, strict read-only separation per [protocol.md](../../research/protocol.md) §2 — `0` edits to author code, artifacts, reports, checkpoints, or global ledgers)
- **Date (UTC)**: 2026-11-26
- **Formal Verdict**: **`ACCEPT WITH ERRATA`** (Stage 1 Oxford-Spires `360 s` single-seed GPU + pure-CPU TLS geometry evidence is independently verified, leak-free, and scientifically honest with 4 non-blocking errata below; **`G16` and `G17` remain `open`** pending geometry-vs-NVS tuning, Stage 2 M3DGR D01 post-occlusion ghosting, and multi-seed validation).

---

## 1. Independent Code-Health, AST & Isolation Audit (`code_health.md`)

Independently re-run by Reviewer (`python3 research/tools/code_metrics.py`, `CUDA_VISIBLE_DEVICES="" OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 python3 scripts/dens_g2_test.py && python3 scripts/dens_g1_test.py`, `build_phase2_dbg_workcopy.py --check`, `check_links.py`):

| Gate / Invariant | Budget / Requirement | Independent Reviewer Observation | Status |
| --- | --- | --- | --- |
| `train_slam.py` longest fn `training()` | `<= 3100` (net `<= 0` vs post-`SCHED-B2` `3100`, `<= 3109` HEAD) | **`3072`** (`-28` vs post-`SCHED-B2`, `-37` vs HEAD); extracted helpers `_compute_weighted_rgb_loss=51`, `_run_densify_and_merge_step=36` (`<= 60`) | **PASS** |
| `train_slam.py` lines / CLI flags | Joint Phase 2 waiver; 6 `[DENS-G2, experimental]` default-OFF flags | `lines=7503`, `flags=254`; all 6 `[DENS-G2, experimental]` flags verified default-OFF in `parser.add_argument` | **PASS (waiver)** |
| `scene/gaussian_model.py` lines & longest fn | Keep helpers short; no `_merge_close_points_impl` bloat | `lines=1515` (`+230`), longest `_merge_close_points_impl` shrank **`169 -> 158`** (`-11`), `extend_xyz=118 <= 150` | **PASS** |
| `utils/dens_slam_adapter.py` AST & deps | All functions `<= 150` lines; `0` torch/CUDA/ROS imports | `max_fn_len = 85` (`adapt_densify_masks`); `0` forbidden imports | **PASS** |
| Pure-CPU parity & hook latency gate | `dens_g2_test` & `dens_g1_test` PASS; 4 hooks `P95 <= 15.0 ms` | `dens_g2_test` **`7/7` PASS** (`mode='off'` passthrough on pure-CPU `GaussianModel`, quat `7.77e-16`, `init_2k` P95 `7.83 ms`, `fov_2kx32` `5.72 ms`, `densify_100k` `3.00 ms`, `merge_20k` `4.34 ms`); `dens_g1_test` **`7/7` PASS** | **PASS** |
| Workcopy & frozen repo isolation | `--check` clean; `0` edits to frozen repos & `sched_b2/` | `build_phase2_dbg_workcopy.py --check` consistent; `gs_a6/source/repo`, `oxford_spires/integration/source/repo`, and `cross_dataset/oxford_spires/sched_b2/` untouched (`0` delta) | **PASS** |
| Markdown link hygiene | `0` new broken links in `DENS-G2` docs | `python3 research/tools/check_links.py` (`links=9181`): `0` broken links in `dens_g2_report.md` and `dens_g2_checkpoint.md` (only 5 pre-existing unmounted external archive links under `research/archive/`) | **PASS** |

---

## 2. Independent Raw-Artifact Cross-Verification (`g1`, `bg`, `bdg` vs `b0_r2`, `b3a`, `bd`)

Every reported metric in [dens_g2_report.md](dens_g2_report.md) was independently verified directly against persisted raw files (`terminal_*.pth` loaded on CPU, `tls_eval/*/geometry_metrics.json`, `tls_360s_summary.json`, `sched_b2_eval_summary.json`, `phase2_dbg_arm_summary.json`, `model/prune_log.csv`, `model/merge_log.csv`, `model/fps_log.csv`, `model/tmr_r3/terminal/manifest.json`, `governance/leak_watchdog_status.json`, `gpu_telemetry_summary.json`):

### 2.1 Zero-Leakage, Zero Post-Replay Offline Training & Hardware Lock Parity
- All 4 `phase2_dbg` arms (`g1`, `bg`, `bd`, `bdg`) and `b3a` verified: `guard_status.json` `exit_code=0`, `post_hard_overrun_sec=0.0`, `consumed_progress_max=359.9959 s`; `tmr_r3/terminal/manifest.json` `stop_gate_valid=True`, `map_mutation_after_deadline=False`, `out_of_bounds_completions=[]`, `overrun_contaminated=False`; `leak_watchdog_status.json` `status="clean"`, **`leaks_detected=0`**.
- All arms ran under identical `gpu_telemetry_summary.json`: `active_throttle_mode="external_hw_lock"`, `power_limit_w=100.0 W`, `median=max graphics_clock_mhz=1455.0 MHz`, `vram_limit_mib=6144.0` (`fraction=0.5`), **`0` OOM**.
- Direct CPU `torch.load` of `terminal_*.pth` verified exact fixed-`N` cap compliance:
  - `g1`: `595,835 <= 613,056` (`N_B0` cap) — **PASS**
  - `bg`: `591,777 <= 593,098` (`N_B3a` cap) — **PASS**
  - `bdg`: `571,080 <= 593,098` (`N_B3a` cap, `-3.71%` fewer Gaussians) — **PASS**

### 2.2 Official 360 s TLS Surface Geometry, NVS-128, Forgetting & Mechanism Cross-Check

| Metric (Independent Raw Re-computation) | `b3a` (`B3a` ref) | **`g1`** (`B0+G`) | **`bg`** (`B3a+G`) | **`bdg`** (`B3a+D+G`) | Matches Report? |
| --- | ---: | ---: | ---: | ---: | :---: |
| TLS `acc` mean / med / p95 (m) (`geometry_metrics.json`) | `0.4166 / 0.0980 / 2.6342` | `0.3282 / 0.0679 / 1.9401` | `0.3588 / 0.0952 / 1.9715` | **`0.2944 / 0.0832 / 1.5045`** | Exact |
| TLS `comp` mean / med / p95 (m) | `0.8752 / 0.1351 / 5.3036` | **`0.8208 / 0.1068 / 4.9241`** | `0.8986 / 0.1353 / 5.5586` | `0.8624 / 0.1320 / 5.3381` | Exact |
| TLS `chamfer` (m) / `F1@0.05` / `F1@0.10` | `0.6459 / 0.2109 / 0.4444` | **`0.5745 / 0.2926 / 0.5480`** | `0.6287 / 0.2137 / 0.4485` | `0.5784 / 0.2329 / 0.4720` | Exact |
| TLS `verified_cameras` / `recon_points` (`tls_points=32,674,489`) | `248 / 4,430,092` | `248 / 4,373,260` | `248 / 4,378,119` | `248 / 4,340,139` | Exact |
| NVS `in23` PSNR mean / med / SSIM / LPIPS | `14.566 / 16.261 / 0.5742 / 0.5645` | `14.463 / 15.545 / 0.5880 / 0.5341` | `14.174 / 15.579 / 0.5707 / 0.5612` | `13.858 / 14.507 / 0.5688 / 0.5681` | Exact |
| NVS `out105` PSNR mean / med | `12.566 / 12.236` | `11.697 / 10.832` | `11.670 / 10.974` | `11.334 / 10.129` | Exact |
| NVS `all128` PSNR / SSIM / LPIPS | `12.925 / 0.5626 / 0.5468` | `12.194 / 0.5698 / 0.5188` | `12.120 / 0.5588 / 0.5386` | `11.787 / 0.5555 / 0.5456` | Exact |
| $\Delta_{\mathrm{forget}}$ mean / med / P90 (`n=216`, `0` MD5 bad) | `-1.397 / -0.948 / +2.920` | `-0.991 / -0.237 / +2.697` | `-0.974 / -0.369 / +1.997` | `-1.152 / -0.325 / +1.699` | Exact |
| `prune_log.csv` sum(`n_clone` / `n_split` / `n_prune_union`) | `94,126 / 567,396 / 1,257,140` | `89,295 / 841,528 / 1,348,500` | `90,068 / 749,434 / 1,325,416` | `81,237 / 756,402 / 1,326,852` | Exact |
| `merge_log.csv` (`5` calls) sum(`n_merged_groups`) | `33,452` | **`12,207`** (`-63.5%`) | **`14,138`** (`-57.7%`) | **`9,477`** (`-71.7%`) | Exact |
| `fps_log.csv` med / P10 / mean (`iter/s`) | `15.70 / 13.66 / 17.54` | `14.80 / 13.26 / 17.67` | `15.00 / 14.00 / 17.77` | `16.20 / 14.24 / 18.99` | Exact |
| `torch` alloc / reserved & `nvidia-smi` peak (MiB) | `1399 / 3530` & `4263` | `1399 / 3330` & `4233` | `1360 / 3506` & `4405` | `1377 / 3408` & `4199` | Exact |

---

## 3. Audit Errata & Findings (Basis for `ACCEPT WITH ERRATA`)

All quantitative metrics and epistemic boundaries (`not_measured` disclosures and `G16`/`G17` remaining `open`) are verified accurate. The following 4 non-blocking errata must stay attached to the `DENS-G2` record:

1. **Erratum G-E1 — Minor Configuration Description Slip on `B3a` IS Weights (`dens_g2_report.md` §2 L45) & `b0_r2` Torch VRAM Qualifier (§3.3 L104)**:
   - [dens_g2_report.md](dens_g2_report.md) §2 L45 describes `bg` as `(on B3a three-tier scheduler without IS weights)`. Independent inspection of `output/graduation/phase2_dbg/bg/governance/actual_train_command.json` and `output/graduation/sched_b2_r3/b3a/governance/actual_train_command.json` confirms `B3a`, `bg`, `bd`, and `bdg` all ran **WITH `--sched_b2_use_is_weights` enabled** (plus `--sched_b2_anchor_slots 24`; observed `is_weights` in `bg` = `[0.620, 1.614]`, `b3a` = `[0.630, 1.544]`).
   - Also in §2 L44–45, `g1`/`bg` relied on default `--dens_g2_tau_static_densify 0.65` and `--dens_g2_quarantine_hits 2` (not explicitly passed on CLI), and §3.3 L104 cites `b0_r2` `torch` peak `988 / 3,854 (r4)` without repeating the `REV-SCHED-B2` Erratum E1 `unverified_in_persisted_r4` qualifier. None of these affects any measured `DENS-G2` arm metric or conclusion.
2. **Erratum G-E2 — Minor Accounting Labels (`prune_log.csv` Row Count & `GiB` vs `GB` Rounding)**:
   - `prune_log.csv` contains `26` rows (`b3a`, `g1`, `bg`), `29` rows (`bd`), and `28` rows (`bdg`) including 1 extra non-periodic row (`kind != 'densify'` header/init/terminal convention), though the cumulative `n_clone` / `n_split` / `n_prune_union` sums reported in §3.3 match raw disk sums exactly.
   - §4 L128 writes `torch_reserved <= 3.51 GiB` alongside the exact binary conversion `3.25–3.42 GiB` (`3,330–3,506 MiB` = `3.252–3.424 GiB`, `3.51 GB` decimal). Launch Ledger §2 wall times (`471–472 s`) reflect full launcher wrapper wall time vs `guard_status.json` `elapsed_sec` (`468.10 / 467.99 / 468.92 / 468.51 s`).
3. **Erratum G-E3 — `b0_r2` Direct TLS & Stage 2 M3DGR D01 Post-Occlusion Ghosting Strictly `not_measured` (Disclosed by Author)**:
   - Verified `tls_360s_summary.json` records `b0_r2` as `not_measured` (`0` `admitted_depth/*.npz` files), so `g1` (`chamfer=0.5745 m`, `F1@0.10=0.5480`) has no direct paired `b0_r2` TLS delta. Stage 2 M3DGR D01 dynamic anti-ghosting (`-30%` target) remains strictly `not_measured` (`/media/zcyf/新加卷` unmounted / `Dynamic01.bag` absent).
4. **Erratum G-E4 — Pre-Existing `GS-A5` Non-RGB `:cloud:` Shutdown-Drain Erratum & `bdg` Waived Module D Latency (Disclosed by Author)**:
   - Confirmed `g1`, `bg`, `bdg` (and `b3a`) recorded `ledger_closed=False` solely from the pre-existing 3 non-RGB `:cloud:` shutdown-drain errors while all `248/248` RGB cameras and `7,415` / `7,440` / `7,890` optimizer completions resolved with `0` conflicts/leaks; TLS used `gradient_roster_rgb_verified_nvs_only.json`.
   - Confirmed `bdg` recorded `hard_stops=["cred_p95_ms=32.87"]` (waived per coordinator `#58`; Module D concurrency, not Module G) and `evicted_zero_replay_rate = 12/216 (5.56%)`.

---

## 4. Scientific Qualification & Graduation Gate Verdict

- **Verified Stage 1 Achievements**: Module G wired cleanly with negative `training()` and `_merge_close_points_impl` growth, strict fixed-`N` budget conservation (`<= cap` on all 3 arms), `< 8 ms` P95 pure-CPU hook latency, `-57.7%` to `-71.7%` reduction in voxel merges, tail forgetting P90 reduction (`+2.920 -> +1.997 / +1.699 dB`), and genuine equal-budget 360 s TLS geometry gains (`bg` `acc -13.86%`; `bdg` `acc -29.33%`, `acc_p95 -42.89%`, `chamfer -10.44%`, `F1@0.10 +0.0276` at `-3.7%` fewer Gaussians; `g1` best overall `chamfer=0.5745 m` & `F1@0.10=0.5480`).
- **Why `G16` and `G17` Stay `open`**: (1) Held-out `in23` raw PSNR dropped `-0.261` (`g1`), `-0.392` (`bg`), and `-0.708 dB` (`bdg`), failing the prereg `>= baseline - 0.10 dB` NVS non-degradation tolerance; (2) direct `b0_r2` TLS pair and Stage 2 D01 post-occlusion ghosting (`-30%` target) are `not_measured`; (3) single seed (`seed=1`) on Oxford only.
- **Reviewer Sign-Off**: **`ACCEPT WITH ERRATA`**. Ready for `closed_limited` Stage 1 ledger closure (`G16` & `G17` remain `open`).
