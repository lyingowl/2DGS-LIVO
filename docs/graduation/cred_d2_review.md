# Independent Scientific & Code-Health Review — `REV-CRED-D2`

- **Reviewed Experiment**: `CRED-D2` (Phase 2 Integration Round 2, [goal_tree.md](../../research/goal_tree.md) row `G15` / Innovation I / Module D; 3-module `bdg` pilot feeds `G17`)
- **Reviewed Artifacts**:
  - Pre-registration: [cred_d2_prereg.md](cred_d2_prereg.md)
  - Architect Landing & Close Checkpoint: [cred_d2_landing.md](../arch/cred_d2_landing.md) · [cred_d2_checkpoint.md](../arch/cred_d2_checkpoint.md)
  - Stage 1 Report: [cred_d2_report.md](cred_d2_report.md)
  - Dossier: [CRED-D2/meta.md](../../research/experiments/closed/CRED-D2/meta.md)
  - Code & Suites: [utils/cred_slam_adapter.py](../../utils/cred_slam_adapter.py), [ros_bridge.py](../../ros_bridge.py), [scene/__init__.py](../../scene/__init__.py), [train_slam.py](../../train_slam.py), [scripts/cred_d2_test.py](../../scripts/cred_d2_test.py), [build_phase2_dbg_workcopy.py](../../cross_dataset/oxford_spires/phase2_dbg/build_phase2_dbg_workcopy.py), [train_phase2_dbg.sh](../../cross_dataset/oxford_spires/phase2_dbg/train_phase2_dbg.sh)
  - Persisted Raw Runs & TLS Eval: `output/graduation/phase2_dbg/{bd,bdg}/`, `output/graduation/phase2_dbg/tls_eval/`, `output/graduation/sched_b2_r3/b3a/`, `output/graduation/sched_b2/b0_r2/`
- **Reviewer**: Independent Swarm Reviewer (`@verifier`, strict read-only separation per [protocol.md](../../research/protocol.md) §2 — `0` edits to author code, artifacts, reports, checkpoints, or global ledgers)
- **Date (UTC)**: 2026-11-26
- **Formal Verdict**: **`ACCEPT WITH ERRATA`** (Every reported metric in `cred_d2_report.md` and `cred_d2_checkpoint.md` independently verified verbatim against raw disk artifacts with zero numerical discrepancies; 4 honestly disclosed non-blocking errata recorded below; **`G15` and `G17` remain `open`** pending Track B unseen-category evaluation, Track A M3DGR D01/D02 dynamic mapping, and live-SLAM CPU latency optimization to `<= 20.0 ms`).

---

## 1. Independent Code-Health, AST & Isolation Audit (`code_health.md`)

Independently re-run by Reviewer (`python3 research/tools/code_metrics.py`, `CUDA_VISIBLE_DEVICES="" OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 python3 scripts/cred_d2_test.py && python3 scripts/cred_d1_test.py`, `git diff` on `ros_bridge.py` & `scene/__init__.py`, `build_phase2_dbg_workcopy.py --check`, `check_links.py`):

| Gate / Invariant | Budget / Requirement | Independent Reviewer Observation | Status |
| --- | --- | --- | --- |
| `ros_bridge.py` net growth | `<= +8` net lines (`1319` baseline) | **`1325`** (`+6`, `+10/-4`); thin `cred_adapter=None`, `accept_odom_stamp`, and `return_cpu_points=False` hooks verified via `git diff` | **PASS** |
| `scene/__init__.py` net growth & leakage invariant | `<= +12` net lines (`2201` baseline); strictly **outside `_cameras_lock`** & `not is_test_frame` only | **`2210`** (`+9`, `+27/-18`); `git diff` verified `if _cred_on and not is_test_frame:` executes immediately after `_notify_dynamic_order(...)` outside `_cameras_lock` inside fail-open `try/except` | **PASS** |
| `train_slam.py` longest fn `training()` | `<= 3100` (net `<= 0` growth; no `training()` waiver) | **`3072`** (`-28` vs post-`SCHED-B2` `3100`, `-37` vs HEAD `3109`); extracted `_compute_weighted_rgb_loss=51` lines (`<= 60`) | **PASS** |
| `train_slam.py` lines / CLI flags | Joint Phase 2 waiver; 6 `[CRED-D2, experimental]` default-OFF flags | `lines=7503`, `flags=254`; all 6 `[CRED-D2, experimental]` flags verified default-OFF in `parser.add_argument` | **PASS (waiver)** |
| `utils/cred_slam_adapter.py` AST & deps | All functions `<= 150` lines; `0` torch/CUDA/ROS imports | `max_fn_len = 112` (`process_keyframe`); `0` forbidden imports | **PASS** |
| Pure-CPU parity & D02 latency gate | `cred_d2_test` & `cred_d1_test` PASS; idle D02 `P95 <= 20.0 ms` | `cred_d2_test` **`6/6` PASS** (`mode='off'` `1.52 us/call`, D02 `320×240` `n=84` `P95 = 18.66 ms <= 20.0 ms`, `cv2_threads=1`); `cred_d1_test` **`7/7` PASS** | **PASS** |
| Workcopy & frozen repo isolation | `--check` clean; `0` edits to frozen repos & `sched_b2/` | `build_phase2_dbg_workcopy.py --check` consistent; `CausalReplayBridge.get_cred_lidar_points` caches only causally-released train clouds; frozen repos untouched | **PASS** |
| Markdown link hygiene | `0` new broken links in `CRED-D2` docs | `python3 research/tools/check_links.py` (`links=9181`): `0` broken links in `cred_d2_report.md` and `cred_d2_checkpoint.md` (only 5 pre-existing unmounted external archive refs under `research/archive/`) | **PASS** |

---

## 2. Independent Raw-Artifact Cross-Verification (`bd` & `bdg` vs `b3a`)

Every metric in [cred_d2_report.md](cred_d2_report.md) was independently verified directly from raw persisted artifacts (`cred_d2_summary.json`, `cred_d2_log.csv`, `sched_b2_eval_summary.json`, `phase2_dbg_arm_summary.json`, `tls_eval/*/geometry_metrics.json`, `gpu_telemetry_summary.json`, `governance/guard_status.json`, `governance/leak_watchdog_status.json`, `model/tmr_r3/terminal/manifest.json`, `terminal_*.pth`):

### 2.1 Zero-Leakage, Zero Post-Replay Offline Training & Emulation Parity
- Both `bd` and `bdg` verified: `guard_status.json` `exit_code=0` (`468.92 s` / `468.51 s`), `post_hard_overrun_sec=0.0`, `consumed_progress_max=359.9959 s`; `tmr_r3/terminal/manifest.json` `stop_gate_valid=True`, `map_mutation_after_deadline=False`, `out_of_bounds_completions=[]`, `overrun_contaminated=False`; `leak_watchdog_status.json` `status="clean"`, **`leaks_detected=0`** (`r4_events = 113,182` / `109,200`).
- Identical Laptop RTX 3060 6 GB lock verified in `gpu_telemetry_summary.json`: `active_throttle_mode="external_hw_lock"`, `power_limit_w=100.0 W`, `median=max graphics_clock_mhz=1455.0 MHz`, `vram_limit_mib=6144.0` (`fraction=0.5`), **`0` OOM**.
- Identical single-thread CPU pinning verified inside `cred_d2_summary.json`: `cv2_num_threads=1`, `cv2_pinned=True`, `env_pinned=True`, `omp_num_threads="1"`, `openblas_num_threads="1"`.

### 2.2 Quantitative Metrics Cross-Check

| Metric (Independent Raw Re-computation) | `b3a` (`B3a` ref) | **`bd`** (`B3a+D`) | **`bdg`** (`B3a+D+G`) | Matches Report? |
| --- | ---: | ---: | ---: | :---: |
| `cred_d2_summary.json`: `frames` (`boot` / `empty_fb`) | `off` | `248` (`1` / `4`; `n=243` LiDAR) | `248` (`1` / `4`; `n=243` LiDAR) | Exact |
| `cred_d2_summary.json`: `odom_accepted / rejected` | `off` | `0 / 0` (`causal_replay`) | `0 / 0` (`causal_replay`) | Exact |
| Live-SLAM CPU latency `mean / P50 / P90 / P95 / max` (ms) | `off` | `21.39 / 19.92 / 23.91 / 29.42 / 55.12` | `22.32 / 19.93 / 29.41 / 32.87 / 99.12` | Exact |
| Active `C_i -> Module B` `is_weights` (`[min, max]` / mean / med) | `[0.630, 1.544]` / `0.9980` / `1.0000` | `[0.250, 2.500]` / `0.9387` / `0.8758` | `[0.250, 2.500]` / `0.9385` / `0.8760` | Exact |
| NVS `in23` PSNR mean / med / SSIM / LPIPS | `14.566 / 16.261 / 0.5742 / 0.5645` | `14.354 / 16.271 / 0.5688 / 0.5757` | `13.858 / 14.507 / 0.5688 / 0.5681` | Exact |
| NVS `out105` PSNR mean / med | `12.566 / 12.236` | `12.167 / 11.399` | `11.334 / 10.129` | Exact |
| NVS `all128` PSNR / SSIM / LPIPS | `12.925 / 0.5626 / 0.5468` | `12.560 / 0.5485 / 0.5670` | `11.787 / 0.5555 / 0.5456` | Exact |
| $\Delta_{\mathrm{forget}}$ mean / med / P90 (`n=216`, `0` MD5 bad) | `-1.397 / -0.948 / +2.920` | `-1.261 / -0.834 / +1.984` | `-1.152 / -0.325 / +1.699` | Exact |
| Evicted `0`-replay (`n=216`) | `5` (`2.31%`) | `7` (`3.24%`) | `12` (`5.56%`) | Exact |
| TLS `acc` mean / med / p95 (m) (`geometry_metrics.json`) | `0.4166 / 0.0980 / 2.6342` | `0.3635 / 0.0837 / 2.2253` | **`0.2944 / 0.0832 / 1.5045`** | Exact |
| TLS `comp` mean / `chamfer` / `F1@0.05` / `F1@0.10` | `0.8752 / 0.6459 / 0.2109 / 0.4444` | `0.8901 / 0.6268 / 0.2317 / 0.4699` | **`0.8624 / 0.5784 / 0.2329 / 0.4720`** | Exact |
| Iters (`eff`) / `N_term` (`.pth`) / `iter/s` med / P10 | `7,390 (7,365) / 593,098 / 15.70 / 13.66` | `8,129 (8,101) / 619,784 / 17.30 / 14.26` | `7,917 (7,890) / 571,080 / 16.20 / 14.24` | Exact |
| `torch` alloc / reserved & `nvidia-smi` peak (MiB) | `1399.4 / 3530.0` & `4263.0` | `1494.8 / 3846.0` & `4560.0` | `1376.5 / 3408.0` & `4199.0` | Exact |
| `gradient_roster` `ledger_closed` | `False`* | **`True`** (`0` errors) | `False`* (`248/248` RGB clean) | Exact |

---

## 3. Audit Errata & Findings (Basis for `ACCEPT WITH ERRATA`)

Every numerical claim in `cred_d2_report.md` and `cred_d2_checkpoint.md` matched raw artifacts verbatim (`0` numerical errors). The following 4 non-blocking errata (all truthfully disclosed by the author) remain attached to the `CRED-D2` record:

1. **Erratum D-E1 — Live-SLAM Concurrent CPU Latency Miss (`bd` Hard Stop `29.42 ms`, `bdg` Waived `32.87 ms`)**:
   - Independently confirmed in `cred_d2_summary.json` & `phase2_dbg_arm_summary.json`: despite verified `cv2/OMP/OPENBLAS=1` pinning and idle D02 pure-CPU `P95 = 18.38 ms` (gate `18.66 ms <= 20.0 ms`), live-SLAM GIL/CPU contention stretched `P95` to **`29.42 ms`** on `bd` (triggering the prereg `> 20.0 ms` hard stop) and **`32.87 ms`** on `bdg` (waived per coordinator `#58` to complete the 4-arm matrix). Confirmed zero training throughput degradation (`+10.2%` on `bd`, `+3.2%` on `bdg`) because `0.7 Hz` ingest executes outside `_cameras_lock` (`~2.1%–2.3%` ingest duty cycle).
2. **Erratum D-E2 — Oxford Static `in23` Mean Non-Regression Tolerance Exceeded (`-0.212 dB` `bd`, `-0.708 dB` `bdg`)**:
   - On static Oxford `in23`, `bd` mean PSNR was `14.354 dB` (`-0.212 dB` vs `B3a` `14.566 dB`), exceeding the preregistered `<= 0.10 dB` static non-regression bound (while median PSNR rose `+0.010 dB` to `16.271 dB`, $\Delta_{\mathrm{forget}}$ P90 improved `-0.936 dB`, and TLS `acc` improved `-12.7%` / `F1@0.10 +0.0256`). On `bdg`, `in23` mean dropped `-0.708 dB` and `evicted_zero_replay_rate` was `12/216 (5.56%)`, while TLS `acc` dropped `-29.33%` and `chamfer` dropped `-10.44%`.
3. **Erratum D-E3 — `odom_desawtooth` `0/0` Under Causal Replay & 1-Row `cred_d2_log.csv` (Disclosed by Author)**:
   - Confirmed `odom_accepted=0, odom_rejected=0` in `cred_d2_summary.json` because Oxford `--causal_replay_dir` bypasses ROS ATS `_sync_callback_impl` (live ROS odom de-sawtooth remains verified only by pure-CPU unit tests until live ROS / derived D01/D02 bag replay). Confirmed `cred_d2_log.csv` logs 1 run-level summary row rather than per-frame `C_i` rows; active `C_i -> Module B` propagation is independently corroborated by the `is_weights` distribution shift (`[0.630, 1.544]` -> `[0.250, 2.500]`).
4. **Erratum D-E4 — Unmeasured Track B & Dynamic Track A Scope + `bdg` Pre-Existing `:cloud:` Drain Erratum (Disclosed by Author)**:
   - Epistemic truthfulness verified: Track B unseen-category macro-F1, pixel-level known-pedestrian F1, and Track A M3DGR D01/D02 dynamic PSNR/anti-ghosting are strictly marked **`not_measured`** (Oxford has zero motion labels and is treated solely as a static-scene sanity/interoperability test). `bd` achieved full `ledger_closed=True`, while `bdg` carried only the pre-existing non-RGB `:cloud:10434` shutdown-drain erratum (`248/248` RGB cameras clean).

---

## 4. Scientific Qualification & Graduation Gate Verdict

- **Verified Stage 1 Achievements**: Clean, thin, zero-leakage core integration (`ros_bridge.py +6`, `scene/__init__.py +9`, `training() -37` net), `6/6` pure-CPU parity + idle `18.66 ms` P95 gate, `98.38%` (`243/247`) real sparse LiDAR credibility execution online, verified live `C_i -> Module B` and `q_hat -> Module G` cross-module interoperability, `+10.2%` (`bd`) / `+3.2%` (`bdg`) throughput gain, `-0.936` / `-1.221 dB` tail forgetting P90 reduction, and strong TLS geometry gains (`bd` `acc -12.7%`, `F1@0.10 +0.0256`; `bdg` `acc -29.33%`, `chamfer -10.44%`, `F1@0.10 +0.0276`).
- **Why `G15` and `G17` Stay `open`**: (1) Track B unseen-category macro-F1 (`>= 0.60`), pixel-level pedestrian F1 (`>= 0.75`), and Track A M3DGR D01/D02 dynamic anti-ghosting are `not_measured`; (2) live-SLAM concurrent CPU P95 (`29.42 / 32.87 ms`) exceeded `20.0 ms`; (3) static Oxford `in23` mean PSNR (`-0.212 dB`) exceeded the `<= 0.10 dB` static non-regression bar.
- **Reviewer Sign-Off**: **`ACCEPT WITH ERRATA`**. Ready for `closed_limited` Stage 1 ledger closure (`G15` & `G17` remain `open`).
