# CRED-D3 — Pre-registration: Half-Resolution DIS Optical Flow (`fast_dis`) for Live-SLAM `P95 <= 20 ms` & Oxford Static NVS Recovery

- **Experiment ID**: `CRED-D3` (Phase A Freeze Gate F1, mapped to [goal_tree.md](../../research/goal_tree.md) row `G15`, Module D / Innovation I, Priority #2)
- **Architect Landing Note**: [cred_d3_landing.md](../arch/cred_d3_landing.md)
- **Dossier**: [CRED-D3/meta.md](../../research/experiments/closed/CRED-D3/meta.md)
- **Predecessor Evidence**: [cred_d2_report.md](cred_d2_report.md) · [cred_d2_review.md](cred_d2_review.md) (`ACCEPT WITH ERRATA` `D-E1..D-E4`)
- **Date (UTC)**: 2026-11-27
- **Status**: **`active`** (user-authorized Option 1 Phase A; pure-CPU D02 sweep & unit gate completed before Phase A GPU execution).

---

## 1. Motivation & Errata Targeted (`REV-CRED-D2`)

`CRED-D2` proved end-to-end Module D stability (`0` leaks, `0` OOM, `bd` `ledger_closed=True`), active `C_i -> Module B` handoff ($\Delta_{\mathrm{forget}}$ P90 `+2.920 -> +1.984 / +1.699 dB`), and strong 360 s TLS geometry improvement (`bd` `acc -12.7%`, `bdg` `acc -29.3% / chamfer -10.44%`), while leaving three concrete engineering/quality errata (`D-E1..D-E3`) to fix prior to Freeze Gate F1:

1. **Close `D-E1` (Live-SLAM concurrent CPU latency `29.42 / 32.87 ms > 20.0 ms`)**: Replace `320×240` Farneback (`~10.9 ms` flow, `18.38–19.78 ms` idle total P95, leaving `< 1.6 ms` headroom for live-SLAM GIL contention) with half-resolution `160×120` OpenCV DIS-Ultrafast (`fast_dis`: `~0.39 ms` flow, **`<= 10.0 ms` idle P95** -> **`> 10 ms` concurrency headroom** so live-SLAM P95 stays strictly **`<= 20.0 ms`**).
2. **Close `D-E2` (Oxford static `in23` mean PSNR `-0.212 dB` on `bd` vs `<= 0.10 dB` tolerance)**: Combine `fast_dis`'s cleaner static posterior (`stat42` `% STATIC`: `76.52% -> 85.65%`, `stat42` nominal FPR `-63.2%`: `0.1155 -> 0.0425`, static `C_i` mean `0.7534 -> 0.8417`) with an elevated soft loss floor (`--cred_d2_soft_floor 0.25` vs `0.05`) so static foliage/high-parallax regions on Oxford are not photometrically under-weighted while retaining TLS accuracy and forgetting-tail gains.
3. **Close `D-E3` (1-row `cred_d2_log.csv` granularity)**: Upgrade `SlamCredibilityAdapter.write_log_csv` to emit **per-keyframe telemetry rows** (`frame_uid, dt_prev_ms, dtheta_rad, trans_m, frame_cred_c, dyn_ratio, unc_ratio, q_mean, total_ms, flow_ms`) alongside `cred_d2_summary.json`.

---

## 2. Pure-CPU Frozen D02 Optical-Flow Backend Sweep (Locked `fast_dis` Selection)

Executed with `OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 CUDA_VISIBLE_DEVICES=""` (`cv2.setNumThreads(1)`) on frozen `output/graduation/diag_d/d02_eval_pairs.npz` (`84` frames, `320×240`, zero target-class semantic prior):

| Candidate Preset | Flow `mean / P95` (ms) | Total `mean / P50 / P90 / P95 / max` (ms) | Sparse `AUROC_g / AUROC_d` | Sparse `Rec@FPR5` (`F1@FPR5`) | Dense `AUROC_g` (`Rec@FPR5`) | `stat42` nom FPR / `% STATIC` | `C_i` `stat42 / dyn42` | Stationary Ped FP mean (`99/195/308/314/316`) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| `fast_preset` (`fb@1.0`) | `10.89 / 11.27` | `17.53 / 17.15 / 18.15 / 19.78 / 31.07` | `0.7131 / 0.7072` | `0.2630 (0.3187)` | `0.7084 (0.2346)` | `0.1155 / 76.52%` | `0.7534 / 0.7055` | `3.43%` (`1.33/1.03/14.45/0.36/0.00`) |
| `dis_ultrafast@1.0` | `0.82 / 0.94` | `7.55 / 7.35 / 8.20 / 8.80 / 11.01` | `0.7770 / 0.7456` | `0.4565 (0.4202)` | `0.7909 (0.4582)` | `0.0365 / 86.23%` | `0.8557 / 0.7117` | `4.13%` (`1.67/1.03/17.58/0.36/0.00`) |
| **`dis_ultrafast@0.5` (`fast_dis`)** | **`0.39 / 0.48`** | **`6.94 / 6.87 / 7.50 / 7.69 / 8.75`** | **`0.7906 / 0.7523`** | **`0.4651 (0.4130)`** | **`0.8040 (0.4398)`** | `0.0425 / 85.65%` | **`0.8417 / 0.6849`** | **`2.10%`** (`1.33/1.03/7.42/0.73/0.00`) |
| `dis_fast@0.5` | `0.60 / 0.66` | `6.99 / 6.91 / 7.44 / 7.62 / 9.01` | `0.7880 / 0.7488` | `0.4638 (0.4099)` | `0.8004 (0.4406)` | **`0.0313 / 87.20%`** | `0.8551 / 0.7071` | `2.97%` (`1.00/1.03/12.11/0.73/0.00`) |
| `dis_fast@1.0` | `1.62 / 1.82` | `8.29 / 8.14 / 9.03 / 9.11 / 9.92` | `0.7718 / 0.7399` | `0.4593 (0.4164)` | `0.7867 (0.4580)` | `0.0275 / 88.24%` | `0.8699 / 0.7338` | `3.66%` (`1.67/1.03/15.23/0.36/0.00`) |

**Locked `fast_dis` decision**: **`flow_backend="dis_ultrafast", flow_scale=0.5`** (`160×120`). It beats `fast_preset` on every single axis (`2.57x` faster total P95 `19.78 -> 7.69 ms <= 10.0 ms`, `28x` faster flow `10.89 -> 0.39 ms`, sparse `AUROC_g` **`0.7131 -> 0.7906`** `>= 0.71`, dense `AUROC_g` `0.7084 -> 0.8040`, `Rec@FPR5` **`0.2630 -> 0.4651`** `>= 0.25`, stationary-pedestrian FP `-38.8%`: `3.43% -> 2.10%`, and `C_i` contrast tripled `+0.0479 -> +0.1568`) and outperforms `dis_fast@0.5` on AUROC, Rec@FPR5, F1@FPR5, flow speed, max latency, and stationary-pedestrian FP.

---

## 3. Phase A Oxford `360 s` Verification Arms (Serialized Laptop-Emulated 6 GB GPU)

Executed identically to `CRED-D2` (`external_hw_lock` `100.0 W / 1455 MHz` + `6144 MiB` cap, `seed=1`, `OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1`, private loopback `roscore`, `oxford_guard.py 480s/419s`, `b1_leak_watchdog.py`, zero post-replay offline training):

| Arm | Key Flags | Purpose |
| --- | --- | --- |
| **`bd_d3`** (`B3a + CRED-D3`) | `B3a` + `--cred_d2_mode fast_dis --cred_d2_odom_desawtooth --cred_d2_loss_weight --cred_d2_soft_floor 0.25 --cred_d2_feed_sched_b --cred_d2_log_csv <run>/cred_d2_log.csv` | Verify live-SLAM `P95 <= 20.0 ms` (`D-E1`), Oxford static `in23` recovery (`<= 0.10 dB` drop vs `B3a`, `D-E2`), per-keyframe CSV (`248` rows, `D-E3`), and retained TLS / $\Delta_{\mathrm{forget}}$ P90 gains |
| **`bdg_d3`** (`B3a + CRED-D3 + DENS-G3`) | `bd_d3` + locked `DENS-G3` (`--dens_g2_mode full --dens_g2_credibility_source module_d` + `DENS-G3` tuple, fixed `N <= 593,098`) | Freeze Gate F1 3-module combined candidate verifying live-SLAM `P95 <= 20.0 ms`, static NVS recovery, TLS geometry (`chamfer -10%` class), and $\Delta_{\mathrm{forget}}$ tail protection |

---

## 4. Pass Criteria, Stop Rules & Epistemic Boundaries

### Pass Criteria (Phase A Freeze Gate F1)
1. **Pure-CPU Gate (`scripts/cred_d2_test.py` + `scripts/cred_d1_test.py`)**: `fast_dis` D02 pinned 1-thread **`P95 <= 10.0 ms`**, **`AUROC_g >= 0.71`**, **`Rec@FPR5 >= 0.25`**, exact 10-column per-frame CSV (`84` rows), `mode='off'` passthrough, `max_fn_len <= 150`, and `7/7` `cred_d1_test.py` backward-compatibility PASS.
2. **Live-SLAM Concurrency Latency (`D-E1`)**: Both `bd_d3` and `bdg_d3` achieve **`cred_p95_ms <= 20.0 ms`** under live Oxford `360 s` SLAM execution.
3. **Static NVS Non-Regression & Geometry (`D-E2`)**: `bd_d3` holds Oxford `in23` mean PSNR within **`<= 0.10 dB`** of `B3a` (`14.566 dB`, i.e., `>= 14.466 dB`) while preserving TLS `acc` improvement over `B3a` (`< 0.4166 m`) and $\Delta_{\mathrm{forget}}$ P90 `< +2.5 dB`.
4. **Per-Frame Telemetry & Safety (`D-E3`)**: `cred_d2_log.csv` contains `248` per-keyframe rows matching `cred_d2_summary.json`; `0` test leaks; `0` OOM (`torch_reserved <= 4.5 GB`); median `iter/s` drop `<= 15%` vs `B3a`.

### Hard Stop Rules
- Any held-out test leakage (`b1_leak_watchdog > 0`);
- Peak VRAM `> 4.5 GB` (`torch_reserved`) or CUDA OOM;
- Live-SLAM `cred_p95_ms > 20.0 ms` (no silent waiver);
- Median `iter/s` drop `> 15%` vs `B3a`.

### Truthful Epistemic Boundaries (Unchanged from `CRED-D2`)
- Oxford-Spires (`360 s`) has **zero dynamic motion labels** and serves strictly as a static-scene non-regression, concurrency-latency, and 3-module interoperability verification.
- **Track B unseen-category macro-F1**, **pixel-accurate known-pedestrian F1**, and **Track A M3DGR D01/D02 dynamic anti-ghosting (`>= 3` seeds)** remain **`not_measured`** (`G15` remains `open`) until self-collected unknown-category sequences and mounted `/media/zcyf/新加卷` / regenerated `Dynamic01.bag` are evaluated.
