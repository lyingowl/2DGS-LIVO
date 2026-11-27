# SCHED-B2 — Stage 1 Paired Oxford-Spires GPU Pilot Report

- **Experiment ID**: `SCHED-B2` (Goal [goal_tree.md](../../research/goal_tree.md) row `G14` / Module B — Innovation II)
- **Pre-registration**: [sched_b2_prereg.md](sched_b2_prereg.md)
- **Architect Landing / Close Checkpoint**: [sched_b2_landing.md](../arch/sched_b2_landing.md) · [sched_b2_checkpoint.md](../arch/sched_b2_checkpoint.md)
- **Dossier**: [SCHED-B2/meta.md](../../research/experiments/closed/SCHED-B2/meta.md)
- **GPU Emulation Harness**: [laptop_gpu_emulation.md](../arch/laptop_gpu_emulation.md) ([utils/gpu_laptop_emu.py](../../utils/gpu_laptop_emu.py))
- **Date (UTC)**: 2026-11-26
- **Headline Verdict (Stage 1, `seed=1`, Oxford-Spires `360 s`)**: **Mechanism & anti-starvation targets PASSED cleanly; NVS/forgetting & absolute host-throttled efficiency are MIXED (requires honest follow-up tuning rather than claiming full G14 graduation on single-seed Stage 1)**.
  - Evicted zero-replay rate cut from **`51.85%` (`112/216`) → `3.24%` (`7/216`)** (`< 5%` target **PASS**).
  - Terminal live-window `min_updates` lifted from **`1` → `6` (`== u_floor`)** (`>= 6` target **PASS**).
  - Zero held-out test leakage (`b1_leak_watchdog = 0` on both arms), zero CUDA OOM under strict `6144 MiB` VRAM cap, `0.0%` median `iter/s` drop (`16.30` vs `16.30 iter/s`; `+9.3%` more completed optimizer steps: `7,857` vs `7,189`), and lower peak VRAM (`torch_reserved_max 3.09 GiB` vs `3.76 GiB`; `nvidia-smi` peak `4071 MiB` vs `4689 MiB`).
  - Online forgetting $\Delta_{\mathrm{forget}} = \mathrm{PSNR}_{\mathrm{leave}} - \mathrm{PSNR}_{\mathrm{final}}$ (all `216/216` evicted train frames, `0` MD5 mismatches): Arm B1 achieved mean **`-1.170 dB`** (satisfies `<= 1.5 dB` absolute threshold, median `-1.053 dB` vs B0 `-0.892 dB`, positive-forgetting fraction `22.2%` vs B0 `26.4%`), but B0 had a slightly more negative mean (`-1.546 dB`, because B0 concentrated `1,804` replay steps onto `104` frames while starving `112` frames at `0` replays).
  - Official held-out NVS-128 (zero post-replay offline training): primary `in23` PSNR `14.451 dB` (B1) vs `14.724 dB` (B0, `-0.273 dB`), generalization `out105` PSNR `12.634 dB` (B1) vs `12.519 dB` (B0, `+0.115 dB`), `all128` mean `12.960 dB` vs `12.915 dB` (`+0.045 dB`; median `12.723` vs `12.450 dB`, `+0.274 dB`).

---

## 1. Epistemic Separation (Tracks A / B / C)

| Track | Scope in This Report | Status |
| --- | --- | --- |
| **Track A (Online Causal GPU, 6 GB Laptop Emulation)** | Paired 360 s Oxford-Spires causal replay (`seed=1`) under user-locked `100.0 W / 1455 MHz` desktop RTX 3060 + `6144 MiB` VRAM cap; zero post-replay offline training; official NVS-128 (`in23` primary per DEC-014, `out105`, `all128`) and online leave-window snapshots (`216/216` evicted frames). | **Measured (Stage 1, 1 seed)** |
| **Track B (Pure-CPU Pre-Gate / Offline Parity)** | [scripts/sched_b2_test.py](../../scripts/sched_b2_test.py) (`5/5` PASS in `/usr/bin/python3` & `surfel_splatting`), `code_metrics.py`, R3 workcopy assembly (`build_sched_b2_workcopy.py`), CPU preflight (`prepare_sched_b2.py`). | **PASS (0 CUDA)** |
| **Track C (Mechanism, Budget & Telemetry)** | Evicted zero-replay rate, terminal window `min_updates`/`p10`/`median`, tier counts, clipped IS weight distribution, `b1_leak_watchdog`, `fps_log.csv` throughput, 1 Hz GPU clock/power/VRAM telemetry. | **Measured** |
| **Explicitly `not_measured` (Out of Stage 1 Scope)** | Stage 1 CPU cKDTree TLS geometry (`~320 s`, skipped per [sched_b2_prereg.md](sched_b2_prereg.md) §5); Stage 2 M3DGR Dynamic01 (`D01`, external archive `/media/zcyf/新加卷` unmounted); 3-seed variance (`G8`); `A5` first-order historical gradient projection (deferred per prereg §3). | **`not_measured`** |

---

## 2. Exact Commands & Laptop-GPU Emulation Configuration

- **Host GPU & Emulation Profile**:
  - Physical GPU: Desktop `NVIDIA GeForce RTX 3060` (`12288 MiB`, default `170 W / 2100 MHz`, 3584 CUDA cores, CC 8.6).
  - User applied hardware lock prior to GPU execution: `sudo nvidia-smi -i 0 -pm 1 && sudo nvidia-smi -i 0 -pl 100 && sudo nvidia-smi -i 0 -lgc 210,1455`.
  - Both Arm B0 and Arm B1 ran identically through `utils.gpu_laptop_emu --device 0 --vram-limit-mib 6144 --no-hw-lock --telemetry-jsonl ... --summary-json ... --run-script <workcopy>/train_slam.py -- ...` (strict `torch.cuda.set_per_process_memory_fraction(0.5, device=0)`, `effective_allocator_limit_mib = 6018.125`, no software pacing).
  - Observed 1 Hz GPU telemetry confirmed **`active_throttle_mode = "external_hw_lock"`**, **`power_limit_w = 100.0 W`**, and **`median = max graphics_clock_mhz = 1455.0 MHz`** throughout both runs.
- **Runtime Environment**: `/home/zcyf/anaconda3/envs/surfel_splatting/bin/python` (PyTorch `2.4.1+cu121`, CUDA active; `gs_env` absent on host) + `/opt/ros/noetic/setup.bash` + private ephemeral loopback `roscore` (no `rosbag play`; private `roscore` terminated on exit, verified zero lingering processes).
- **Inputs (Verified Local, Read-Only)**:
  - Replay: `output/cross_dataset/oxford_spires/runs/20261119T_oxf_ram_fix/replay` (`10,468` events: `6,725` KFs, `3,743` clouds, `source_bag_run_id = 20261119T_oxf_ram_fix`).
  - Split manifest: `output/cross_dataset/oxford_spires/integration/inputs/official_cam0_split.json` (`in23` / `out105`).
  - Calibration: `config/pinhole_oxford_320x240.yaml`.
- **Execution Commands**:
  - CPU pre-gates:
    ```bash
    python3 scripts/sched_b2_test.py
    python3 research/tools/code_metrics.py
    python3 cross_dataset/oxford_spires/sched_b2/build_sched_b2_workcopy.py --write
    python3 cross_dataset/oxford_spires/sched_b2/build_sched_b2_workcopy.py --check
    ```
  - Paired Stage 1 preparation & launch (active SQLite/logs on `/dev/shm/sched_b2_run/{b0_r2,b1_r2}` after warming read-only replay page cache; persisted to `output/graduation/sched_b2/{b0_r2,b1_r2}`):
    ```bash
    /home/zcyf/anaconda3/envs/surfel_splatting/bin/python cross_dataset/oxford_spires/sched_b2/prepare_sched_b2.py --arm b0 --run-id 20261125T_sched_b2_b0_r2 --run-dir /dev/shm/sched_b2_run/b0_r2
    /home/zcyf/anaconda3/envs/surfel_splatting/bin/python cross_dataset/oxford_spires/sched_b2/prepare_sched_b2.py --arm b1 --run-id 20261125T_sched_b2_b1_r2 --run-dir /dev/shm/sched_b2_run/b1_r2
    bash cross_dataset/oxford_spires/sched_b2/train_sched_b2.sh --arm b0 --run-id 20261125T_sched_b2_b0_r2 --run-dir /dev/shm/sched_b2_run/b0_r2
    bash cross_dataset/oxford_spires/sched_b2/train_sched_b2.sh --arm b1 --run-id 20261125T_sched_b2_b1_r2 --run-dir /dev/shm/sched_b2_run/b1_r2
    ```
  - Stage 1 NVS-128 + Online $\Delta_{\mathrm{forget}}$ Evaluation (skipping TLS per prereg §5):
    ```bash
    source /opt/ros/noetic/setup.bash
    /home/zcyf/anaconda3/envs/surfel_splatting/bin/python cross_dataset/oxford_spires/sched_b2/eval_sched_b2.py --run-dir /dev/shm/sched_b2_run/b0_r2 --arm b0
    /home/zcyf/anaconda3/envs/surfel_splatting/bin/python cross_dataset/oxford_spires/sched_b2/eval_sched_b2.py --run-dir /dev/shm/sched_b2_run/b1_r2 --arm b1
    ```

---

## 3. Launch Ledger (All Runs Including Failures & Diagnostics)

| # | UTC | Run / Target | Touched CUDA | Outcome | Notes & Root Cause |
| --- | --- | --- | --- | --- | --- |
| 1 | 2026-11-26T07:17Z | `scripts/sched_b2_test.py` + `prepare_sched_b2.py` + `--write-argv-only` | No (`0 GPU`) | **PASS** | `5/5` CPU tests PASS, `code_metrics.py` clean, `cuda_initialized=false`. |
| 2 | 2026-11-26T07:25Z | Arm B0 attempt 1 (`20261125T_sched_b2_b0`, `output/graduation/sched_b2/b0`) | Yes (init only) | **FAILED (`exit 124`, 480s guard timeout before READY)** | `faulthandler` + SQLite benchmark isolated host `/dev/sda3` (5400 RPM SMR HDD `ST2000DM005-2U9102`, load avg `20–30`) taking **`134.014 s` for a single 1-row SQLite `COMMIT`** (`frame_lifecycle.csv.sqlite3`), vs `0.0003 s` on `/dev/shm` tmpfs. `0` optimizer steps, `0` leaks. Failed directory preserved untouched at `output/graduation/sched_b2/b0`. |
| 3 | 2026-11-26T07:58Z | Read-only OS page-cache warm (`10,469` files, `1275.9 MB`) | No | **PASS (`1932.6 s`)** | Loaded read-only Oxford replay into 17 GB RAM page cache without modifying replay path or bytes. |
| 4 | 2026-11-26T08:31Z | **Arm B0 (`20261125T_sched_b2_b0_r2`, `baseline_b5`)** | Yes | **PASS (`exit 0`, `477.97 s`)** | `consumed_progress=359.996 s`, `7,213` iters (`7,189` eff opt), `0` leaks, `216/216` leave snapshots, `gradient_attribution_closed=true`. Persisted to `output/graduation/sched_b2/b0_r2/`. |
| 5 | 2026-11-26T08:40Z | **Arm B1 (`20261125T_sched_b2_b1_r2`, `sched_b2_a4`)** | Yes | **PASS (`exit 0`, `470.61 s`, w/ R4 cloud-drain erratum)** | `consumed_progress=359.996 s`, `7,884` iters (`7,857` eff opt), `0` leaks, `216/216` leave snapshots, `7,857/7,857` RGB steps resolved (`0` missing/conflicts/chain errors). See §6 for pre-existing `A5 cloud:10434` shutdown-drain `integrity_service.json` erratum. Persisted to `output/graduation/sched_b2/b1_r2/`. |
| 6 | 2026-11-26T08:51Z | `eval_sched_b2.py --arm b0` | Yes (`23.69 s`) | **PASS (`exit 0`)** | Official NVS-128 (`in23`/`out105`/`all128`) + `216/216` online $\Delta_{\mathrm{forget}}$ evaluated (`0` MD5 mismatches). |
| 7 | 2026-11-26T08:57Z | `eval_sched_b2.py --arm b1` | Yes (`23.30 s`) | **PASS (`exit 0`)** | Official NVS-128 (`in23`/`out105`/`all128`) + `216/216` online $\Delta_{\mathrm{forget}}$ evaluated (`0` MD5 mismatches) via RGB-verified derived roster while preserving raw `gradient_roster.json` untouched. |

---

## 4. Quantitative Stage 1 Results (Arm B0 vs Arm B1)

### 4.1 Budget Coverage, Starvation & Adapter Mechanism (Track C)

| Metric | Arm B0 (`baseline_b5`, `b0_r2`) | Arm B1 (`sched_b2_a4`, `b1_r2`) | Delta (B1 − B0) | Prereg Target | Verdict |
| --- | ---: | ---: | ---: | --- | --- |
| Total iterations (`360 s` terminal) | `7,213` | **`7,884`** | `+671 (+9.3%)` | — | — |
| Effective optimizer completions (`R4`) | `7,189` | **`7,857`** | `+668 (+9.3%)` | — | — |
| Unique gradient cameras | `248` | `248` | `0` | — | Matched |
| Evicted accepted train frames | `216` | `216` | `0` | — | Matched |
| **Evicted zero-replay count / rate** | `112 / 216` (**`51.85%`**) | **`7 / 216` (`3.24%`)** | **`-48.61 pp`** | **`< 5%`** | **PASS** |
| Replayed unique evicted UIDs | `104 / 216` (`48.1%`) | **`209 / 216` (`96.8%`)** | `+105 (+48.6 pp)` | — | — |
| Total replay updates / median replays per evicted KF | `1,804` / `0.0` (max `61`) | `1,899` / **`5.0`** (max `46`) | `+95` / `+5.0` | — | — |
| **Terminal window `min_updates`** | `1` | **`6`** | **`+5`** | **`>= u_floor (6)`** | **PASS** |
| Terminal window `p10` / `median` / `max` updates | `2.1` / `7.5` / `15` | **`6.1`** / **`9.0`** / `22` | `+4.0` / `+1.5` | — | — |
| Three-tier selection counts | N/A (`mode=off`) | `T1_urg=497`, `T1_flr=997`, `T2_win=4484`, `T3_rep=1906` | — | Active | Verified |
| Clipped IS weight $w_i^{\mathrm{IS}}$ (`min/med/mean/max`) | `1.0 / 1.0 / 1.0 / 1.0` | `0.615 / 1.000 / 0.998 / 1.761` | Clipped in `[0.25, 2.50]` | Bounded | Verified |

### 4.2 Real Online Forgetting $\Delta_{\mathrm{forget}} = \mathrm{PSNR}_{\mathrm{leave}} - \mathrm{PSNR}_{\mathrm{final}}$ (Track A/C)

Measured identically on both arms across all `216 / 216` evicted train keyframes (`--sched_b2_snapshot_every 1`, `0` dropped snapshots, `0` render errors, `0` MD5 mismatches against `replay/keyframes/*.npz`). Lower (more negative) $\Delta_{\mathrm{forget}}$ means less forgetting (negative = net PSNR gain after leaving the window).

| Subset / Statistic | Arm B0 (`b0_r2`) | Arm B1 (`b1_r2`) | Delta (B1 − B0) |
| --- | ---: | ---: | ---: |
| **All evicted (`n=216`)**: `PSNR_leave` mean (dB) | `16.432` | `16.439` | `+0.008` |
| **All evicted (`n=216`)**: `PSNR_final` mean (dB) | `17.977` | `17.609` | `-0.368` |
| **All evicted (`n=216`)**: $\Delta_{\mathrm{forget}}$ **mean** (dB) | **`-1.546`** | **`-1.170`** | `+0.376` |
| **All evicted (`n=216`)**: $\Delta_{\mathrm{forget}}$ **median** (dB) | `-0.892` | **`-1.053`** | **`-0.161`** (better) |
| **All evicted (`n=216`)**: $\Delta_{\mathrm{forget}}$ **P90** (dB) | `+2.841` | `+3.556` | `+0.715` |
| **Positive-forgetting rate ($\Delta_{\mathrm{forget}} > 0$)** | `57 / 216` (`26.4%`) | **`48 / 216` (`22.2%`)** | **`-4.2 pp`** (better) |
| **Severe-forgetting rate ($\Delta_{\mathrm{forget}} > 1.5\text{ dB}$)** | `39 / 216` (`18.1%`) | **`37 / 216` (`17.1%`)** | **`-0.9 pp`** |
| Replayed subset (`B0 n=104` vs `B1 n=209`) `PSNR_leave → final` | `17.374 → 19.997` (`Δ=-2.624`) | `16.669 → 17.870` (`Δ=-1.201`) | Broadened `2×` coverage |
| Zero-replay subset (`B0 n=112` vs `B1 n=7`) `PSNR_leave → final` | `15.557 → 16.102` (`Δ=-0.545`) | `9.587 → 9.828` (`Δ=-0.241`) | `112 → 7` starved frames |

**Interpretation**: Arm B1 meets the absolute `<= 1.5 dB` $\Delta_{\mathrm{forget}}$ target (`-1.170 dB`), improves median $\Delta_{\mathrm{forget}}$ (`-1.053` vs `-0.892 dB`), and reduces the fraction of evicted frames that actually degrade (`22.2%` vs `26.4%`). However, it does **not** beat Arm B0 on *mean* $\Delta_{\mathrm{forget}}$ (`-1.170` vs `-1.546 dB`), revealing an instructive coverage-vs-depth trade-off under a fixed ~1,900-step replay budget: Arm B0 concentrates ~`17.3` replay updates/frame on `104` frames (driving `PSNR_final = 20.00 dB` on those `104` frames while abandoning `112` frames), whereas Arm B1 spreads ~`9.1` replay updates/frame across `209` frames (`96.8%` coverage).

### 4.3 Official Held-Out NVS-128 (Zero Post-Replay Offline Training, Track A)

Evaluated on the frozen terminal 360 s checkpoints (`terminal_007213.pth` for B0; `terminal_007884.pth` for B1) with identical `official_to_online` Sim3 (`scale=10.496032`, `rot_med=0.795`, `official_n=13`). Historical Laptop `OXF-FULL-B1-R4` reference is shown for context only (different physical laptop vs desktop locked host).

| Split (`n`) | Metric | Hist. `OXF-FULL-B1-R4` (Laptop ref) | Arm B0 (`baseline_b5`, `b0_r2`) | Arm B1 (`sched_b2_a4`, `b1_r2`) | Delta (B1 − B0) |
| --- | --- | ---: | ---: | ---: | ---: |
| **`in23` (primary, DEC-014)** | PSNR mean / med (dB) | `13.963` / `15.018` | **`14.724` / `16.375`** | `14.451` / `15.461` | `-0.273` / `-0.913` |
| **`in23` (primary, DEC-014)** | strict SSIM mean | `0.5328` | **`0.5945`** | `0.5558` | `-0.0387` |
| **`in23` (primary, DEC-014)** | LPIPS VGG mean ↓ | `0.5781` | **`0.5309`** | `0.5657` | `+0.0348` |
| **`out105` (generalization)** | PSNR mean / med (dB) | `12.410` / `12.480` | `12.519` / `11.961` | **`12.634`** / `11.766` | **`+0.115`** / `-0.195` |
| **`out105` (generalization)** | strict SSIM / LPIPS ↓ | `0.5592` / `0.5328` | **`0.5771` / `0.5117`** | `0.5628` / `0.5430` | `-0.0143` / `+0.0312` |
| **`all128` (summary)** | PSNR mean / med (dB) | `12.689` / `12.528` | `12.915` / `12.450` | **`12.960` / `12.723`** | **`+0.045` / `+0.274`** |
| **`all128` (summary)** | strict SSIM / LPIPS ↓ | `0.5545` / `0.5409` | **`0.5802` / `0.5152`** | `0.5616` / `0.5470` | `-0.0187` / `+0.0319` |

### 4.4 Efficiency, GPU Telemetry & Isolation (Track C)

| Metric | Arm B0 (`b0_r2`) | Arm B1 (`b1_r2`) | Prereg Criterion / Hard Stop | Verdict |
| --- | ---: | ---: | --- | --- |
| Guard wall / consumed watermark | `477.97 s` / `359.996 s` (`exit 0`) | `470.61 s` / `359.996 s` (`exit 0`) | `<= 480 s` hard | **PASS** |
| `fps_log.csv` `iter/s` median / P10 / mean | `16.30` / `13.86` / `17.17` | **`16.30`** / `13.46` / **`18.77`** | Relative `<= 15%` drop (**0.0%**) / Abs `>= 20` (`P10 >= 15`) | **Rel PASS / Abs NOT MET** |
| GPU lock mode & clocks (1 Hz telemetry) | `external_hw_lock`, `100 W`, med/max **`1455 MHz`** | `external_hw_lock`, `100 W`, med/max **`1455 MHz`** | Identical profile | **PASS** |
| GPU power draw median / max (W) | `54.47` / `59.99 W` | `54.99` / `59.55 W` | `<= 100 W` | **PASS** |
| Process CUDA `torch_alloc_max` (`r4`) | `988.0 MiB` (`0.96 GiB`) | `1028.1 MiB` (`1.00 GiB`) | — | Clean |
| Process CUDA `torch_reserved_max` (`r4`) | `3854.0 MiB` (`3.76 GiB`) | **`3166.0 MiB` (`3.09 GiB`)** | Hard stop `<= 4.5 GB`; target `<= 3.0 GB` | **Hard Stop PASS / Target slightly over (`3.09 GiB`)** |
| System `nvidia-smi` VRAM min / med / peak | `805` / `2631.5` / `4689.0 MiB` (`~3.79 GiB` proc delta) | `721` / **`2517.0` / `4071.0 MiB`** (`~3.27 GiB` proc delta) | Strict `6144 MiB` cap (`0` OOM) | **0 OOM (B1 `-618 MiB` peak vs B0)** |
| `b1_leak_watchdog` | **`0` leaks** (`103,466` R4 events) | **`0` leaks** (`108,924` R4 events) | `0` leaks (hard stop) | **PASS** |

---

## 5. Prereg Scorecard & Scientific Assessment

| Prereg Requirement ([sched_b2_prereg.md](sched_b2_prereg.md) §4–§5) | Result | Status |
| --- | --- | --- |
| CPU `--sched_b2_mode off` bit-parity (`scripts/sched_b2_test.py`) | `5/5` PASS | **PASS** |
| Evicted zero-replay rate `< 5%` | `51.85% → 3.24%` (`7/216`) | **PASS** |
| Terminal window `min_updates >= u_floor (6)` | `1 → 6` (`p10: 2.1 → 6.1`) | **PASS** |
| Online $\Delta_{\mathrm{forget}} \le 1.5\text{ dB}$ OR $\ge 0.8\text{ dB}$ lower than B0 | B1 mean `-1.170 dB <= 1.5 dB` (median `-1.053` vs B0 `-0.892`, positive-forgetting `22.2%` vs `26.4%`), but B1 mean `+0.376 dB` vs B0 `-1.546 dB` | **CONDITIONAL PASS** (abs met; relative mean did not beat B0) |
| Held-out NVS (`in23` primary, `out105`, `all128`) | `in23`: `-0.273 dB` PSNR (`-0.039` SSIM, `+0.035` LPIPS); `out105`: `+0.115 dB` PSNR; `all128`: `+0.045 dB` mean / `+0.274 dB` med | **MIXED** (slight `in23` trade-off from IS weighting & spread replay) |
| Throughput (`<= 15%` drop vs B0; abs `>= 20 iter/s`, `P10 >= 15`) | `0.0%` median drop (`16.30` vs `16.30`), `+9.3%` total steps; abs `< 20` on both arms under `100 W / 1455 MHz` lock | **Hard Stop PASS / Abs NOT MET** |
| Peak VRAM (`<= 4.5 GB` hard stop; `<= 3.0 GB` target; `0` OOM) | `0` OOM under `6144 MiB` cap; B1 `torch_alloc_max = 1.00 GiB`, `torch_reserved_max = 3.09 GiB`, `nvidia-smi` peak `4071 MiB` (`-618 MiB` vs B0) | **Hard Stop PASS / Target marginal (`+0.09 GiB` reserved)** |
| `b1_leak_watchdog = 0` leaks | `0` leaks on both B0 and B1 | **PASS** |

---

## 6. Errata, Anomalies & Next-Round Recommendations

1. **Arm B1 R4 Cloud Shutdown-Drain Erratum (Disclosed Verbatim)**:
   - `output/graduation/sched_b2/b1_r2/r4/integrity_service.json` recorded 3 integrity errors on a single terminal pointcloud occurrence during `measurement_budget_end` (`2122e66dfb7948c4a10a3cf3cec9ca1e:cloud:10434:duplicate dequeued` and two `invalid branch enqueued`), originating from the pre-existing `GS-A5` `LatestCloudQueue` drain path (unrelated to RGB cameras or `SCHED-B2`).
   - Because `oxford_eval_prepare.py b1-grad-roster` gates `ledger_closed` on `integrity.errors == []`, raw `output/graduation/sched_b2/b1_r2/eval_sched_b2/gradient_roster.json` is preserved untouched with `ledger_closed=false` and `gradient_attribution_closed=false`.
   - Every RGB attribution check on Arm B1 passed cleanly (`7,857/7,857` resolved, `248` unique cameras, `0` missing, `0` unresolved, `0` conflicts, `0` chain errors, `0` post-checkpoint events, `0` leaks), and the derived RGB-verified NVS roster (`gradient_roster_rgb_verified_nvs_only.json`) produced the exact same `official_to_online` Sim3 transform (`scale=10.496032`, `rot_med=0.795`, `official_n=13`) as Arm B0.
2. **Host SMR HDD Bottleneck**:
   - Host root volume `/dev/sda3` (`ST2000DM005-2U9102`) exhibited `134.0 s` single-commit SQLite latency during Arm B0 attempt 1 (`exit 124`). Moving active run I/O to `/dev/shm` tmpfs (`0.0003 s`/commit) after warming read-only replay files into RAM page cache fully resolved the startup stall without changing any algorithm or dataset bytes.
3. **Why `in23` SSIM/LPIPS dipped slightly in Arm B1 & Recommended Follow-up (`SCHED-B2-R2`)**:
   - Hypothesis for next ablation: (a) `--sched_b2_use_is_weights` (`w_is` up to `1.76`) may amplify gradient variance on noisier/under-converged views under Adam; ablating `three_tier` with `--sched_b2_use_is_weights` OFF vs tighter clipping `[0.5, 1.5]` isolates IS weighting vs three-tier rotation; (b) `n_replay_sat = 4.0` rotated `209/216` frames at shallow depth (`~9` steps/frame) — tuning `n_replay_sat` and `u_floor` (e.g., `u_floor=4` or `p_replay_base=0.40`) should improve both `in23` NVS and mean $\Delta_{\mathrm{forget}}$ while keeping zero-replay `< 5%`.
   - Once `SCHED-B2-R2` clears `in23` parity/gain, run full 3-seed (`G8`) + TLS geometry + Stage 2 M3DGR D01 (when `/media/zcyf/新加卷` is mounted).

---

## 7. Persisted Artifacts

- Failed HDD attempt (preserved): `output/graduation/sched_b2/b0/`
- Arm B0 (`baseline_b5`): `output/graduation/sched_b2/b0_r2/` (`eval_sched_b2/sched_b2_eval_summary.json`, `eval_sched_b2/forgetting_per_frame.csv`, `gpu_telemetry_summary.json`, `model/history_replay_summary.json`, `model/sched_b2_leave_snapshots.jsonl`, `terminal_checkpoint/terminal_007213.pth`)
- Arm B1 (`sched_b2_a4`): `output/graduation/sched_b2/b1_r2/` (`eval_sched_b2/sched_b2_eval_summary.json`, `eval_sched_b2/forgetting_per_frame.csv`, `gpu_telemetry_summary.json`, `model/history_replay_summary.json`, `model/sched_b2_leave_snapshots.jsonl`, `terminal_checkpoint/terminal_007884.pth`)
- Code & scripts: [utils/sched_slam_adapter.py](../../utils/sched_slam_adapter.py), [train_slam.py](../../train_slam.py), [scripts/sched_b2_test.py](../../scripts/sched_b2_test.py), [build_sched_b2_workcopy.py](../../cross_dataset/oxford_spires/sched_b2/build_sched_b2_workcopy.py), [prepare_sched_b2.py](../../cross_dataset/oxford_spires/sched_b2/prepare_sched_b2.py), [train_sched_b2.sh](../../cross_dataset/oxford_spires/sched_b2/train_sched_b2.sh), [eval_sched_b2.py](../../cross_dataset/oxford_spires/sched_b2/eval_sched_b2.py).
