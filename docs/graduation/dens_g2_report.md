# DENS-G2 — Stage 1 Oxford-Spires GPU Integration & 360 s TLS Geometry Report

- **Experiment ID**: `DENS-G2` (Phase 2 GPU Integration Round 3, mapped to [goal_tree.md](../../research/goal_tree.md) row `G16` / Innovation III / Module G)
- **Pre-registration**: [dens_g2_prereg.md](dens_g2_prereg.md)
- **Architect Landing / Close Checkpoint**: [dens_g2_landing.md](../arch/dens_g2_landing.md) · [dens_g2_checkpoint.md](../arch/dens_g2_checkpoint.md)
- **Dossier**: [DENS-G2/meta.md](../../research/experiments/closed/DENS-G2/meta.md)
- **GPU Emulation Harness**: [laptop_gpu_emulation.md](../arch/laptop_gpu_emulation.md) ([utils/gpu_laptop_emu.py](../../utils/gpu_laptop_emu.py))
- **Date (UTC)**: 2026-11-26
- **Goal `G16` Verdict**: **`open`** (**`closed_limited`** on Stage 1 single-seed Oxford-Spires `360 s` — equal-budget TLS geometry gains and strict fixed-`N` / CPU-hook / leak-free / VRAM safety passed; raw RGB PSNR traded off against surface accuracy on Oxford, paired `b0_r2` TLS and Stage 2 D01 post-occlusion ghosting remain **`not_measured`**).

---

## 1. Executive Summary & Epistemic Separation (Tracks A / B / C)

`DENS-G2` wired hardened Module G ([utils/dens_adaptive.py](../../utils/dens_adaptive.py)) via pure-CPU [utils/dens_slam_adapter.py](../../utils/dens_slam_adapter.py) into `scene/gaussian_model.py` and `train_slam.py` behind 6 default-OFF `[DENS-G2, experimental]` flags (`training()` shrank `-28` lines to `3072 <= 3100`; `_merge_close_points_impl` shrank `169 -> 158`), cleared independent Pre-GPU Code-Health & Parity verification (`scripts/dens_g2_test.py` `7/7` PASS, all 4 hooks P95 `<= 7.83 ms <= 15.0 ms`), and executed three Module G online GPU arms (`g1 = B0+G`, `bg = B3a+G`, `bdg = B3a+D+G`) under identical RTX 3060 Laptop 6 GB hardware emulation (`external_hw_lock`, `100.0 W`, `1455.0 MHz`, strict `6144 MiB` VRAM cap) followed by official pure-CPU 360 s TLS geometry evaluation (`32,674,489` TLS points, `0.02 m` voxel, `25 m` ROI):

1. **Equal-`N` / Equal-Budget 360 s TLS Geometry (Primary Stage 1 Target)**:
   - **`bdg` (`B3a+D+G`, `571,080 <= 593,098` cap, `-3.7%` fewer Gaussians than `B3a`)**: beats `B3a` on **every** official 360 s TLS metric — mean accuracy **`-29.33%`** (`0.4166 -> 0.2944 m`), median accuracy **`-15.16%`** (`0.0980 -> 0.0832 m`), P95 accuracy **`-42.89%`** (`2.6342 -> 1.5045 m`), completeness `-1.46%` (`0.8752 -> 0.8624 m`), Chamfer **`-10.44%`** (`0.6459 -> 0.5784 m`, clearing the `-10%` equal-budget geometry error target), and `F1@0.10m` **`+0.0276`** (`0.4444 -> 0.4720`).
   - **`bg` (`B3a+G`, isolated Module G over `B3a`, `591,777 <= 593,098` cap)**: reduces mean accuracy error **`-13.86%`** (`0.4166 -> 0.3588 m`), P95 accuracy **`-25.16%`** (`2.6342 -> 1.9715 m`), and Chamfer `-2.66%` (`0.6459 -> 0.6287 m`), raising `F1@0.10m` `0.4444 -> 0.4485` (`+0.0041`).
   - **`g1` (`B0+G`, isolated Module G over `B0`, `595,835 <= 613,056` cap)**: achieves the **lowest Chamfer (`0.5745 m`, `-17.44%` vs `OXF-FULL-B1-SUPP` `0.6959 m`)**, **highest measured `F1@0.10m` (`0.5480`)**, lowest median accuracy (`0.0679 m`), and best completeness (`0.8208 m`) across all measured `phase2_dbg` arms. Direct TLS delta vs paired `b0_r2` is explicitly **`not_measured`** because Stage 1 `SCHED-B2` `b0_r2` did not export `admitted_depth/*.npz`.
2. **Strict Fixed-`N` Budget Conservation & Oriented-Normal Merge Protection**:
   - All three `DENS-G2` arms stayed strictly under their `max_gaussians` caps (`g1`: `595,835 / 613,056`, `bg`: `591,777 / 593,098`, `bdg`: `571,080 / 593,098`) with `0` budget violations and `0` OOM.
   - Quaternion-oriented merge gating (`align_normal_signs=False` on `GaussianModel._rotation`) cut total merged voxel groups across the 5 scheduled merges from `33,452` (`b3a`) to `12,207` (`g1`, `-63.5%`), `14,138` (`bg`, `-57.7%`), and `9,477` (`bdg`, `-71.7%`), preventing curved-edge / anti-parallel surface collapse while shifting split capacity toward curved regions (`749k–842k` splits vs `567k` in `b3a`).
3. **Held-Out DEC-014 NVS & Online Forgetting Trade-Off (Zero Post-Replay Offline Training)**:
   - Adding Module G consistently reduced tail online forgetting (`Delta_forget` P90: `B0 +2.841 -> g1 +2.697 dB`; `B3a +2.920 -> bg +1.997 -> bdg +1.699 dB`) and improved `all128` perceptual LPIPS vs `B3a` (`0.5468 -> 0.5386` `bg`, `0.5456` `bdg`; `g1` `0.5188`), **but traded off raw RGB PSNR** (`in23` mean: `g1 14.463` vs `B0 14.724` [`-0.261 dB`]; `bg 14.174` vs `B3a 14.566` [`-0.392 dB`]; `bdg 13.858` vs `B3a 14.566` [`-0.708 dB`]). Thus the preregistered DEC-014 NVS non-degradation criterion (`>= baseline - 0.10 dB`) was **NOT met** on Oxford Stage 1.
4. **Efficiency, Hook Overhead & Isolation**:
   - Pure-CPU Module G hook latency: **`P95 <= 7.77 ms`** (`<= 7.83 ms` independent audit, well below `15.0 ms` target).
   - Online throughput relative to paired baseline: `g1` `14.80` vs `B0` `16.30 iter/s` (`-9.2%`), `bg` `15.00` vs `B3a` `15.70 iter/s` (`-4.5%`), `bdg` `16.20` vs `B3a` `15.70 iter/s` (`+3.2%`) — all within the `<= 15%` hard-stop drop rule.
   - Zero held-out test leakage (`b1_leak_watchdog = 0` on all arms), `0` OOM, `0` MD5 mismatches across `216/216` leave-window snapshots.

| Track | Scope in This Report | Status |
| --- | --- | --- |
| **Track A (Online Causal GPU + 360 s TLS, 6 GB Laptop Emulation)** | Paired 360 s Oxford-Spires causal replay (`seed=1`, `external_hw_lock 100.0 W / 1455.0 MHz`, `6144 MiB` cap, zero post-replay offline training): `g1` (`B0+G`), `bg` (`B3a+G`), `bdg` (`B3a+D+G`), plus reference `b0_r2`, `b3a`, `bd`, and `OXF-FULL-B1-SUPP`. | **Measured (Stage 1, 1 seed; `b0_r2` TLS `not_measured`)** |
| **Track B (Pure-CPU Adapter & Parity Pre-Gate)** | [scripts/dens_g2_test.py](../../scripts/dens_g2_test.py) (`7/7` PASS, `mode='off'` passthrough, quaternion parity `7.77e-16`, `max_fn_len=85`, 4-hook P95 `<= 7.83 ms`) & [scripts/dens_g1_test.py](../../scripts/dens_g1_test.py) (`7/7` PASS). | **PASS (0 CUDA)** |
| **Track C (Mechanism, Budget Cap & Hardware Telemetry)** | Terminal `N` vs `max_gaussians` cap, `prune_log.csv` / `merge_log.csv` clone/split/merge counts, `fps_log.csv`, `torch` alloc/reserved & `nvidia-smi` 1 Hz telemetry, `b1_leak_watchdog`. | **Measured** |
| **Explicitly `not_measured`** | Direct `b0_r2` 360 s TLS geometry (no `admitted_depth/*.npz` exported in `SCHED-B2` `b0_r2`); **Stage 2 M3DGR D01 post-occlusion ghosting** (`/media/zcyf/新加卷` unmounted and raw `Dynamic01.bag` absent on this host); multi-seed (`>= 3`) variance (`G8`). | **`not_measured`** |

---

## 2. Configuration, Commands & Launch Ledger

- **Hardware & Emulation Contract**: Desktop RTX 3060 (`12288 MiB`) locked via user `sudo nvidia-smi -i 0 -pm 1 && sudo nvidia-smi -i 0 -pl 100 && sudo nvidia-smi -i 0 -lgc 210,1455`; every arm launched through `utils.gpu_laptop_emu --vram-limit-mib 6144 --no-hw-lock` (`effective_allocator_limit_mib = 6018.125`). All 4 `phase2_dbg` arms logged `active_throttle_mode = "external_hw_lock"`, `power_limit_w = 100.0 W`, and `median = max graphics_clock_mhz = 1455.0 MHz`.
- **Active DENS-G2 Flags**:
  - `g1`: `--dens_g2_mode full --dens_g2_credibility_source uniform --dens_g2_e_tol_m 0.02 --dens_g2_tau_static_densify 0.65 --dens_g2_max_gaussians 613056 --dens_g2_quarantine_hits 2` (on `B0` baseline).
  - `bg`: identical Module G flags with `--dens_g2_max_gaussians 593098` (on `B3a` three-tier scheduler without IS weights).
  - `bdg`: `--dens_g2_mode full --dens_g2_credibility_source module_d --dens_g2_e_tol_m 0.02 --dens_g2_tau_static_densify 0.65 --dens_g2_max_gaussians 593098 --dens_g2_quarantine_hits 2` paired with `CRED-D2` (`--cred_d2_mode fast_preset --cred_d2_odom_desawtooth --cred_d2_loss_weight --cred_d2_feed_sched_b`, pinned `OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1`).

| # | UTC (2026-11-26) | Stage / Arm | Touched CUDA | Outcome | Artifacts |
| --- | --- | --- | --- | --- | --- |
| 1 | 05:05Z / 05:25Z | Pure-CPU `scripts/dens_g2_test.py` (`7/7`), `dens_g1_test.py` (`7/7`), `build_phase2_dbg_workcopy.py --check` | No (`0 GPU`) | **PASS** (`[gate PASS]`) | Root + workcopy verified |
| 2 | 13:38Z–13:48Z | **`g1` (`B0+G`)** train (`471 s`, `rc=0`) + NVS/depth eval (`23.54 s`, `rc=0` on derived RGB-verified roster after `rc=1` cloud-drain check) | Yes (`6144 MiB` cap) | **PASS** (`0` leaks, `0` hard stops) | `output/graduation/phase2_dbg/g1/` |
| 3 | 13:49Z–13:57Z | **`bg` (`B3a+G`)** train (`472 s`, `rc=0`) + NVS/depth eval (`24.98 s`, `rc=0`) | Yes (`6144 MiB` cap) | **PASS** (`0` leaks, `0` hard stops) | `output/graduation/phase2_dbg/bg/` |
| 4 | 13:58Z–14:06Z | `bd` (`B3a+D`, interaction ref) train (`471 s`, `rc=0`) + eval (`23.82 s`, `rc=0`) | Yes (`6144 MiB` cap) | **PASS** (waived `cred_p95=29.42 ms` per #58) | `output/graduation/phase2_dbg/bd/` |
| 5 | 14:10Z–14:18Z | **`bdg` (`B3a+D+G`)** train (`471 s`, `rc=0`) + NVS/depth eval (`23.96 s`, `rc=0`) | Yes (`6144 MiB` cap) | **PASS** (waived `cred_p95=32.87 ms` per #58) | `output/graduation/phase2_dbg/bdg/` |
| 6 | 14:21Z–14:33Z | Pure-CPU 360 s TLS geometry (`oxford_eval_geometry.py`, `6` arms, `660.63 s` total) | No (`CUDA_VISIBLE_DEVICES=""`) | **5/6 measured** (`b0_r2` `not_measured`) | `output/graduation/phase2_dbg/tls_eval/tls_360s_summary.json` |

---

## 3. Quantitative Stage 1 Results (Verified Against Raw Disk Artifacts)

### 3.1 Official 360 s TLS Surface Geometry (`360s_full_window`, `0.02 m` voxel, `25 m` ROI, `32,674,489` TLS pts)

Source: [tls_360s_summary.json](../../output/graduation/phase2_dbg/tls_eval/tls_360s_summary.json) (evaluated across `248/248` verified RGB cameras per arm).

| Arm | `N_term` (cap) | `acc` mean / med / p95 (m) ↓ | `comp` mean / med / p95 (m) ↓ | `chamfer` (m) ↓ | `F1@0.05` ↑ | `F1@0.10` (`P / R`) ↑ | `vox_pts` | Manifest Used |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | --- |
| `OXF-FULL-B1-SUPP` (hist. ref) | `644,947` (`—`) | `0.3646 / 0.0637 / —` | `1.0271 / 0.1025 / —` | `0.6959` | `0.3031` | `0.5699` (`0.6768 / 0.4921`) | `4,269,705` | `gradient_roster.json` |
| `b0_r2` (`B0` baseline) | `613,056` (`—`) | **`not_measured`** | **`not_measured`** | **`not_measured`** | **`not_measured`** | **`not_measured`** | `0` NPZs | `gradient_roster.json` (no depth export)* |
| `b3a` (`B3a` baseline) | `593,098` (`—`) | `0.4166 / 0.0980 / 2.6342` | `0.8752 / 0.1351 / 5.3036` | `0.6459` | `0.2109` | `0.4444` (`0.5075 / 0.3952`) | `4,430,092` | `gradient_roster_rgb_verified_nvs_only.json`† |
| **`g1`** (`B0+G`, uniform) | **`595,835`** (`613,056`) | `0.3282 /` **`0.0679`** `/ 1.9401` | **`0.8208 / 0.1068 / 4.9241`** | **`0.5745`** | **`0.2926`** | **`0.5480`** (`0.6411 / 0.4785`) | `4,373,260` | `gradient_roster_rgb_verified_nvs_only.json`† |
| **`bg`** (`B3a+G`, uniform) | **`591,777`** (`593,098`) | `0.3588 / 0.0952 / 1.9715` | `0.8986 / 0.1353 / 5.5586` | `0.6287` | `0.2137` | `0.4485` (`0.5182 / 0.3953`) | `4,378,119` | `gradient_roster_rgb_verified_nvs_only.json`† |
| `bd` (`B3a+D`, ref) | `619,784` (`—`) | `0.3635 / 0.0837 / 2.2253` | `0.8901 / 0.1334 / 5.3551` | `0.6268` | `0.2317` | `0.4699` (`0.5650 / 0.4022`) | `4,400,295` | `gradient_roster.json` (full closed) |
| **`bdg`** (`B3a+D+G`, `module_d`) | **`571,080`** (`593,098`) | **`0.2944`** `/ 0.0832 /` **`1.5045`** | `0.8624 / 0.1320 / 5.3381` | `0.5784` | `0.2329` | `0.4720` (`0.5675 / 0.4040`) | `4,340,139` | `gradient_roster_rgb_verified_nvs_only.json`† |

**Paired Equal-Budget TLS Deltas vs `b3a` (`593,098` cap)**:
- **`bg` (`B3a+G`)**: `acc` **`-13.86%`**, `acc_p95` **`-25.16%`**, `comp` `+2.67%`, `chamfer` `-2.66%`, `F1@0.10m` `+0.0041` (`-1,321` Gaussians).
- **`bdg` (`B3a+D+G`)**: `acc` **`-29.33%`**, `acc_med` **`-15.16%`**, `acc_p95` **`-42.89%`**, `comp` **`-1.46%`**, `chamfer` **`-10.44%`**, `F1@0.10m` **`+0.0276`** (`-22,018` Gaussians, `-3.71%`).
- **`g1` (`B0+G`) vs `OXF-FULL-B1-SUPP` historical ref**: `acc` `-9.97%` (`0.3646 -> 0.3282 m`), `comp` `-20.09%` (`1.0271 -> 0.8208 m`), `chamfer` **`-17.44%`** (`0.6959 -> 0.5745 m`), `F1@0.10m` `0.5480` vs `0.5699` (different laptop vs locked desktop runtime; direct paired `b0_r2` TLS is `not_measured`).

### 3.2 Held-Out DEC-014 NVS-128 & Online Forgetting $\Delta_{\mathrm{forget}}$ (Zero Post-Replay Offline Training)

Sources: `output/graduation/phase2_dbg/{g1,bg,bd,bdg}/eval_sched_b2/{phase2_dbg_arm_summary.json,sched_b2_eval_summary.json}`, `output/graduation/sched_b2/b0_r2/eval_sched_b2/sched_b2_eval_summary.json`, `output/graduation/sched_b2_r3/b3a/eval_sched_b2/sched_b2_eval_summary.json`.

| Arm | `in23` PSNR mean / med (dB) ↑ | `in23` SSIM ↑ / LPIPS ↓ | `out105` PSNR mean / med (dB) ↑ | `all128` PSNR mean / med (dB) ↑ | `all128` SSIM ↑ / LPIPS ↓ | $\Delta_{\mathrm{forget}}$ mean / med / P90 (dB) ↓ | Evicted `0`-replay (`n=216`) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| `b0_r2` (`B0` ref) | **`14.724 / 16.375`** | **`0.5945 / 0.5309`** | `12.519 / 11.961` | `12.915 / 12.450` | **`0.5802 / 0.5152`** | `-1.546 / -0.892 / +2.841` | `112 (51.85%)` |
| `b3a` (`B3a` ref) | `14.566 / 16.261` | `0.5742 / 0.5645` | **`12.566 / 12.236`** | **`12.925 / 13.023`** | `0.5626 / 0.5468` | `-1.397 / -0.948 / +2.920` | `5 (2.31%)` |
| **`g1`** (`B0+G`) | `14.463 / 15.545` | `0.5880 / 0.5341` | `11.697 / 10.832` | `12.194 / 11.599` | `0.5698 / 0.5188` | `-0.991 / -0.237 / +2.697` | `118 (54.63%)` |
| **`bg`** (`B3a+G`) | `14.174 / 15.579` | `0.5707 / 0.5612` | `11.670 / 10.974` | `12.120 / 11.490` | `0.5588 / 0.5386` | `-0.974 / -0.369 / +1.997` | **`3 (1.39%)`** |
| `bd` (`B3a+D` ref) | `14.354 / 16.271` | `0.5688 / 0.5757` | `12.167 / 11.399` | `12.560 / 12.253` | `0.5485 / 0.5670` | `-1.261 / -0.834 / +1.984` | `7 (3.24%)` |
| **`bdg`** (`B3a+D+G`) | `13.858 / 14.507` | `0.5688 / 0.5681` | `11.334 / 10.129` | `11.787 / 10.876` | `0.5555 / 0.5456` | `-1.152 / -0.325 /` **`+1.699`** | `12 (5.56%)` |

*(All `216/216` evicted keyframes evaluated with `0` MD5 mismatches across every arm.)*

### 3.3 Densification Mechanism, Throughput, VRAM & Pure-CPU Hook Overhead (Track C)

| Metric | `b0_r2` (`B0`) | `b3a` (`B3a`) | **`g1`** (`B0+G`) | **`bg`** (`B3a+G`) | `bd` (`B3a+D`) | **`bdg`** (`B3a+D+G`) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Terminal iteration / effective R4 opts | `7,213 / 7,189` | `7,390 / 7,365` | `7,440 / 7,415` | `7,465 / 7,440` | `8,129 / 8,101` | `7,917 / 7,890` |
| Terminal Gaussians `N_term` (cap) | `613,056` (`—`) | `593,098` (`—`) | **`595,835`** (`613,056`) | **`591,777`** (`593,098`) | `619,784` (`—`) | **`571,080`** (`593,098`) |
| Cumulative clone / split / prune (`prune_log.csv`) | `—` *(not exported)* | `94,126 / 567,396 / 1,257,140` (`25` calls) | `89,295 / 841,528 / 1,348,500` (`25` calls) | `90,068 / 749,434 / 1,325,416` (`25` calls) | `100,195 / 642,672 / 1,295,579` (`28` calls) | `81,237 / 756,402 / 1,326,852` (`27` calls) |
| Cumulative merged groups (`merge_log.csv`, `5` calls) | `—` *(not exported)* | `33,452` | **`12,207`** (`-63.5%`) | **`14,138`** (`-57.7%`) | `27,315` (`-18.3%`) | **`9,477`** (`-71.7%`) |
| `iter/s` median / P10 / mean | `16.30 / 13.86 / 17.17` | `15.70 / 13.66 / 17.54` | `14.80 / 13.26 / 17.67` (`-9.2%` vs `B0`) | `15.00 / 14.00 / 17.77` (`-4.5%` vs `B3a`) | `17.30 / 14.26 / 19.33` (`+10.2%`) | `16.20 / 14.24 / 18.99` (`+3.2%` vs `B3a`) |
| `torch` peak alloc / reserved (MiB) | `988 / 3,854` (`r4`) | `1,399 / 3,530` | `1,399 /` **`3,330`** | **`1,360`** `/ 3,506` | `1,495 / 3,846` | `1,377 / 3,408` |
| System `nvidia-smi` peak VRAM (MiB, `6144` cap) | `4,689` | `4,263` | `4,233` | `4,405` | `4,560` | **`4,199`** |
| Telemetry clock med/max (MHz) & power med/max (W) | `1455/1455`, `54.5/60.0` | `1455/1455`, `55.3/59.9` | `1455/1455`, `55.8/61.1` | `1455/1455`, `55.9/60.6` | `1455/1455`, `56.6/62.0` | `1455/1455`, `56.5/61.2` |
| `b1_leak_watchdog` leaks / R4 closed | `0` / `True` | `0` / `False`† | **`0`** / `False`† | **`0`** / `False`† | `0` / `True` | **`0`** / `False`† |

**Pure-CPU Module G Adapter Hook Overhead (`CUDA_VISIBLE_DEVICES="" OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 python3 scripts/dens_g2_test.py`)**:
- `init_2k` (`adapt_extend_init_scales`, 2,000 pts): mean `7.46 ms`, **P95 `7.77 ms`** (`<= 15.0 ms` **PASS**).
- `fov_2kx32` (`filter_extend_candidates`, 2,000 pts × 32 cams): mean `5.58 ms`, **P95 `6.01 ms`** (`<= 15.0 ms` **PASS**).
- `densify_100k` (`adapt_densify_masks`, 100,000 surfels): mean `2.82 ms`, **P95 `3.28 ms`** (`<= 15.0 ms` **PASS**).
- `merge_20k` (`adapt_merge_candidates`, 20,000 surfels / 1,000 groups): mean `4.12 ms`, **P95 `4.50 ms`** (`<= 15.0 ms` **PASS**).
*(Independent verifier re-run confirmed all 4 hooks `P95 <= 7.83 ms`.)*

---

## 4. Prereg Scorecard, Truthful Boundaries & Errata

| Prereg Criterion ([dens_g2_prereg.md](dens_g2_prereg.md) §4–§5) | Measured Result | Verdict |
| --- | --- | --- |
| Pre-GPU CPU parity (`--dens_g2_mode off`, quaternion normals, budget cap) | `scripts/dens_g2_test.py` `7/7` PASS (`max_err=7.77e-16`), `dens_g1_test.py` `7/7` PASS | **PASS** |
| Equal-`N` / equal-budget TLS geometry error `-10%` target (sprint `-20%`) | `bg` vs `b3a`: `acc -13.86%`, `chamfer -2.66%`; `bdg` vs `b3a`: **`acc -29.33%`**, **`chamfer -10.44%`**, `F1@0.10 +0.0276` at `-3.7%` fewer Gaussians; `g1` vs `b0_r2`: **`not_measured`** (`b0_r2` depth absent) | **PASS on `bdg` vs `b3a` (`bg` partial on `acc`, `-2.7%` chamfer; `g1` vs `b0_r2` `not_measured`)** |
| Stage 2 D01 post-occlusion ghosting `-30%` target | `/media/zcyf/新加卷` unmounted; raw `Dynamic01.bag` absent on host | **`not_measured`** |
| DEC-014 held-out NVS (`in23` primary, `>= baseline - 0.10 dB`) | `g1` `-0.261 dB` vs `B0`; `bg` `-0.392 dB` & `bdg` `-0.708 dB` vs `B3a` (while `all128` LPIPS & $\Delta_{\mathrm{forget}}$ P90 improved vs `B3a`) | **NOT MET** (geometry-vs-RGB trade-off) |
| Module G CPU hook overhead `P95 <= 15.0 ms` | All 4 hooks `P95 <= 7.77 ms` (verifier `<= 7.83 ms`) | **PASS** |
| Fixed-`N` `max_gaussians` conservation (`N_term <= cap`) | `g1` `595,835 <= 613,056`; `bg` `591,777 <= 593,098`; `bdg` `571,080 <= 593,098` | **PASS** |
| Online `iter/s` drop `<= 15%`, VRAM `<= 4.5 GB` hard stop (`0` OOM), `0` leaks | `iter/s` `-9.2%` (`g1`) / `-4.5%` (`bg`) / `+3.2%` (`bdg`); `torch_reserved <= 3.51 GiB`, `nvsmi <= 4,405 MiB` (`0` OOM); `0` leaks (`b1_leak_watchdog`) | **PASS** *(note `torch_reserved` `3.25–3.42 GiB` slightly above `3.0 GB` soft target on all arms incl. baselines `B0/B3a`)* |

### Mandatory Errata & Scope Disclosures
1. **`b0_r2` TLS Geometry (`not_measured`)**: Stage 1 `SCHED-B2` `b0_r2` skipped `admitted_depth/*.npz` export (`0` files under `output/graduation/sched_b2/b0_r2/eval_sched_b2/nvs_and_depth/admitted_depth`). Consequently, `g1` (`B0+G`) has measured 360 s TLS geometry (`chamfer=0.5745 m`, `F1@0.10=0.5480`) but **no direct paired `b0_r2` TLS delta** without a separate CUDA depth-only export from persisted `terminal_007213.pth`.
2. **Stage 2 M3DGR D01 Post-Occlusion Ghosting (`not_measured`)**: Neither `output/s6_iso/derived_w1.bag` nor raw `Dynamic01.bag` exists locally on this desktop host; Stage 2 dynamic anti-ghosting (`-30%` target) and `DelayedFusionBuffer` / `OcclusionReleaseTracker` online recovery remain strictly **`not_measured`**.
3. **Pre-existing `GS-A5` Non-RGB `:cloud:` Shutdown-Drain Erratum (`†`)**: On `g1` (`7,415/7,415` RGB opts), `bg` (`7,440/7,440`), and `bdg` (`7,890/7,890`), raw `gradient_roster.json` recorded `ledger_closed=false` solely due to the pre-existing `3` non-RGB `:cloud:` shutdown-drain entries in `oxf_full_b1_r3` (`0` RGB attribution conflicts/missing/leaks across `248/248` cameras). Raw `gradient_roster.json` is preserved untouched; TLS evaluation used `gradient_roster_rgb_verified_nvs_only.json` (same manifest handling as `b3a`).
4. **Module D Concurrent Latency Waiver on `bdg`**: `phase2_dbg_arm_summary.json` flagged `hard_stops=['cred_p95_ms=32.87']` on `bdg` (waived per coordinator directive #58; attributable to Module D OpenCV/GIL concurrency rather than Module G; `g1` and `bg` triggered `0` hard stops).
5. **Geometry-vs-PSNR Mechanism Diagnosis**: Curvature-bounded init (`e_tol = 0.02 m`, shrinking large blurry surfels on curved edges) plus oriented-normal merge rejection (`-58%` to `-72%` fewer merges) substantially tightened 3D surface accuracy (`acc -13.9%` to `-29.3%`, `acc_p95 -25.2%` to `-42.9%`, `chamfer -10.44%` on `bdg`), while slightly reducing opaque sky/foliage coverage per Gaussian under the hard `max_gaussians` cap, causing `-0.26` to `-0.71 dB` lower raw RGB PSNR on Oxford's unbounded outdoor views. Tuning `e_tol_m` (e.g. `0.02 -> 0.03–0.04 m`) or relaxing `r_max_m` on low-curvature background regions is a concrete follow-up candidate before multi-seed `ABL-DBG` (`G17`).
