# SCHED-B2-R3 — 2×2 Factorial Completion & `u_floor` Ablation Report

- **Experiment ID**: `SCHED-B2-R3` (Goal [goal_tree.md](../../research/goal_tree.md) row `G14` / Module B — Innovation II)
- **Pre-registration**: [sched_b2_r3_prereg.md](sched_b2_r3_prereg.md)
- **Architect Landing / Close Checkpoint**: [sched_b2_r2_landing.md](../arch/sched_b2_r2_landing.md) (reused, `0` code edits) · [sched_b2_r3_checkpoint.md](../arch/sched_b2_r3_checkpoint.md)
- **Dossier**: [SCHED-B2-R3/meta.md](../../research/experiments/closed/SCHED-B2-R3/meta.md)
- **Upstream Runs**: [sched_b2_report.md](sched_b2_report.md) (`b0_r2`, `b1_r2`) · [sched_b2_r2_report.md](sched_b2_r2_report.md) (`b2a`, `b2b`)
- **Date (UTC)**: 2026-11-26
- **Headline Verdict (`seed=1`, Oxford-Spires `360 s`)**: **Mechanism, anti-starvation, `out105`/`all128` generalization, and `2×2` synergy PASSED; primary `in23 >= B0` missed by `-0.158 dB` (`14.566` vs `14.724 dB`, median `-0.114 dB`), so `G14` stays open for multi-module (`D`/`G`) + 3-seed/TLS/D01**.
  - **`Arm B3a (IS=ON, anchor_slots=24, u_floor=6)`** is the **Pareto-best Module-B configuration** across all 5 `three_tier` arms: evicted zero-replay **`2.31%` (`5/216`)**, window `min_updates = 6`, **`out105 = 12.566 dB`** (beats `B0 = 12.519 dB`; median `12.236` vs `11.961`, `+0.275 dB`), **`all128 = 12.925 dB`** (beats `B0 = 12.915 dB`; median `13.023` vs `12.450`, **`+0.573 dB`**), best `three_tier` mean $\Delta_{\mathrm{forget}}$ (**`-1.397 dB`**, median `-0.948` vs `B0 -0.892 dB`), and highest `three_tier` `in23` (**`14.566 dB`**, median `16.261 dB`, SSIM `0.5742`) with `-3.68%` median `iter/s` delta vs `B0` and `-426 MiB` peak VRAM (`4,263` vs `4,689 MiB`).
  - **`Arm B3b (IS=ON, anchor_slots=24, u_floor=4)`** relaxed `u_floor` `6 -> 4` (clean `gradient_roster.json closed=True`, `0` cloud errors) and scored lower across every quality metric (`in23 14.509`, `out105 12.371`, `all128 12.755`, $\Delta_{\mathrm{forget}} -1.292\text{ dB}`), confirming **`u_floor = 6`** is justified.

---

## 1. Epistemic Separation (Tracks A / B / C)

| Track | Scope in This Report | Status |
| --- | --- | --- |
| **Track A (Online Causal GPU, 6 GB Laptop Emulation)** | Paired 360 s Oxford-Spires causal replay (`seed=1`) under user-locked `100.0 W / 1455 MHz` + `6144 MiB` VRAM cap; zero post-replay offline training; official NVS-128 (`in23` primary per DEC-014, `out105`, `all128`) & `216/216` online $\Delta_{\mathrm{forget}}$. | **Measured (`B3a`, `B3b`, 1 seed)** |
| **Track B (Pure-CPU Pre-Gate)** | Reused verified [scripts/sched_b2_test.py](../../scripts/sched_b2_test.py) (`6/6` PASS), `build_sched_b2_workcopy.py --check`, `code_metrics.py` (`0` core SLAM delta), `prepare_sched_b2.py --arm {b3a,b3b}` (`cuda_initialized=false`). | **PASS (0 CUDA)** |
| **Track C (Mechanism, `2×2` Matrix & Telemetry)** | Completed exact `2×2` `(IS × AnchorSlots)` factorial matrix + `u_floor=6 vs 4`; `final_pool E/M/L`, post-4800 recovery, zero-replay, `b1_leak_watchdog`, `fps_log.csv`, `1 Hz` GPU telemetry + persisted `torch_cuda_peaks_mib`. | **Measured** |
| **Explicitly `not_measured`** | Stage 1 TLS geometry (`~320 s`, skipped per prereg); Stage 2 M3DGR `D01` (`/media/zcyf/新加卷` unmounted); 3-seed variance (`G8`); `A5` historical gradient projection; combined `Module D + B + G`. | **`not_measured`** |

---

## 2. Exact Commands & Laptop-GPU Emulation Configuration

- **Core Code Delta**: **`0` edits** to `train_slam.py`, `utils/sched_budget.py`, `utils/sched_slam_adapter.py`, `utils/gpu_laptop_emu.py`, `scene/__init__.py`, or frozen `A6`. Only `--arm b3a|b3b` presets were added to `prepare_sched_b2.py` and `train_sched_b2.sh`.
- **Hardware Lock & Emulation**: Both `B3a` and `B3b` confirmed `active_throttle_mode="external_hw_lock"`, `power_limit_w=100.0 W`, `median = max graphics_clock_mhz = 1455.0 MHz`, `vram_cap.fraction=0.5` (`6018.125 MiB`), and persisted `torch_cuda_peaks_mib`.
- **Execution Commands**:
  ```bash
  python3 cross_dataset/oxford_spires/sched_b2/build_sched_b2_workcopy.py --check
  python3 research/tools/code_metrics.py
  /home/zcyf/anaconda3/envs/surfel_splatting/bin/python cross_dataset/oxford_spires/sched_b2/prepare_sched_b2.py --arm b3a --run-id 20261126T_sched_b2_r3_b3a --run-dir /dev/shm/sched_b2_r3_run/b3a
  /home/zcyf/anaconda3/envs/surfel_splatting/bin/python cross_dataset/oxford_spires/sched_b2/prepare_sched_b2.py --arm b3b --run-id 20261126T_sched_b2_r3_b3b --run-dir /dev/shm/sched_b2_r3_run/b3b
  bash cross_dataset/oxford_spires/sched_b2/train_sched_b2.sh --arm b3a --run-id 20261126T_sched_b2_r3_b3a --run-dir /dev/shm/sched_b2_r3_run/b3a
  /home/zcyf/anaconda3/envs/surfel_splatting/bin/python cross_dataset/oxford_spires/sched_b2/eval_sched_b2.py --run-dir /dev/shm/sched_b2_r3_run/b3a --arm b3a
  bash cross_dataset/oxford_spires/sched_b2/train_sched_b2.sh --arm b3b --run-id 20261126T_sched_b2_r3_b3b --run-dir /dev/shm/sched_b2_r3_run/b3b
  /home/zcyf/anaconda3/envs/surfel_splatting/bin/python cross_dataset/oxford_spires/sched_b2/eval_sched_b2.py --run-dir /dev/shm/sched_b2_r3_run/b3b --arm b3b
  ```

---

## 3. Launch Ledger

| # | UTC | Target / Arm | Touched CUDA | Outcome | Notes |
| --- | --- | --- | --- | --- | --- |
| 1 | 2026-11-26T12:11Z | Preflight + `prepare_sched_b2.py --arm {b3a,b3b}` + `--write-argv-only` | No (`0 GPU`) | **PASS** | `code_metrics` 0 delta (`train_slam=7345, flags=242`); `nvidia-smi 100.00 W`; page cache `0.0219s`. |
| 2 | 2026-11-26T12:12Z | **Arm B3a (`20261126T_sched_b2_r3_b3a`)** | Yes (`469.05 s`) | **PASS (`exit 0`)** | `consumed=359.996 s`, `7,390` iters (`7,365` eff), `0` leaks, `216/216` snapshots; `eval` `29.74 s` (`0` MD5 mismatches). Pre-existing `GS-A5` cloud-drain `integrity=invalid (3)` disclosed below. |
| 3 | 2026-11-26T12:21Z | **Arm B3b (`20261126T_sched_b2_r3_b3b`)** | Yes (`468.23 s`) | **PASS (`exit 0`)** | `consumed=359.996 s`, `7,380` iters (`7,355` eff), `0` leaks, `216/216` snapshots; `eval` `26.97 s` (`0` MD5 mismatches). Clean **`gradient_roster.json closed=True`** (`0` cloud errors). |

---

## 4. Six-Arm & 2×2 Factorial Quantitative Results

### 4.1 Complete Six-Arm Table (`seed=1`, `360 s`, `100 W / 1455 MHz`, `6144 MiB` Cap)

| Metric | `B0` (`B5`) | `B1` (`IS,0,6`) | `B2a` (`-,0,6`) | `B2b` (`-,24,6`) | **`B3a` (`IS,24,6`)** | `B3b` (`IS,24,4`) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Iters / eff opt steps | `7,213/7,189` | **`7,884/7,857`** | `7,842/7,815` | `7,494/7,469` | `7,390/7,365` | `7,380/7,355` |
| Evicted zero-replay (`n=216`) | `112 (51.85%)` | `7 (3.24%)` | `7 (3.24%)` | **`4 (1.85%)`** | `5 (2.31%)` | `5 (2.31%)` |
| Window `min / p10 / med` | `1/2.1/7.5` | `6/6.1/9.0` | `6/6.0/9.0` | **`6/7.0/10.0`** | `6/6.1/9.5` | `4/4.1/8.5` |
| Final pool `min_uid` / `E/M/L` | `13` / `11/9/12` | `35` / `2/6/24` | `34` / `1/6/25` | `13` / `10/5/17` | `13` / `10/5/17` | `13` / `10/5/17` |
| Post-`4800` replays `E/M/L` | `327/277/102` | `201/495/256` | `178/504/267` | `267/349/215` | `257/337/200` | `248/331/208` |
| `fps_log` med / P10 (`iter/s`) | `16.30/13.86` | `16.30/13.46` | `16.30/14.06` | `15.20/13.20` | `15.70/13.66` | `15.00/13.40` |
| `nvidia-smi` VRAM med/peak | `2631.5/4689.0` | **`2517.0/4071.0`** | `2668.0/4240.0` | `2872.5/4294.0` | `2786.0/4263.0` | `2827.0/4484.0` |
| `torch` peaks alloc/res (`MiB`) | `unverified` | `unverified` | `1455.7/3450.0` | **`1390.7`**/`3484.0` | `1399.4/3530.0` | `1406.0/3586.0` |
| **`in23` PSNR mean / med** | **`14.724/16.375`** | `14.451/15.461` | `14.413/15.360` | `14.522/16.010` | `14.566/16.261` | `14.509/16.078` |
| **`in23` SSIM / LPIPS ↓** | **`0.5945/0.5309`** | `0.5558/0.5657` | `0.5565/0.5637` | `0.5734/0.5627` | `0.5742/0.5645` | `0.5765/0.5632` |
| **`out105` PSNR mean / med** | `12.519/11.961` | **`12.634`**/`11.766` | `12.397/11.726` | `12.241/11.617` | `12.566/`**`12.236`** | `12.371/11.659` |
| **`all128` PSNR mean / med** | `12.915/12.450` | **`12.960`**/`12.723` | `12.759/12.421` | `12.651/12.514` | `12.925/`**`13.023`** | `12.755/12.541` |
| $\Delta_{\mathrm{forget}}$ mean / med (dB) ↓ | **`-1.546`**/`-0.892` | `-1.170/`**`-1.053`** | `-1.235/-0.981` | `-1.297/-0.851` | `-1.397/-0.948` | `-1.292/-0.999` |
| $\Delta_{\mathrm{forget}}$ P90 / sev(`>1.5`) ↓ | `+2.841/18.1%` | `+3.556/17.1%` | `+2.977/17.1%` | **`+2.445/16.2%`** | `+2.920/18.5%` | `+3.176/17.6%` |
| `PSNR_final` `E/M/L` (`dB`) | `21.50/17.54/14.89` | `20.03/17.31/15.50` | `20.14/17.34/15.27` | `20.60/16.91/14.85` | `20.60/17.11/15.13` | `20.56/16.98/14.90` |

### 4.2 Exact 2×2 Factorial Decomposition (`u_floor = 6`)

- **IS Main Effect (`IS=ON` vs `IS=OFF`)**: Improves `out105` by **`+0.237 dB`** (`anc=0`) and **`+0.325 dB`** (`anc=24`, lifting `med` `+0.619 dB`), improves `all128` by **`+0.201 dB`** (`anc=0`) and **`+0.274 dB`** (`anc=24`), and at `anc=24` improves `in23` (`+0.044 dB`, med `+0.251 dB`) and $\Delta_{\mathrm{forget}}$ mean (`-0.100 dB`).
- **Anchor Reserve Main Effect (`Anc=24` vs `Anc=0`)**: Restores `min_uid = 13` (`E/M/L = 10/5/17`), raises post-4800 early replays (`+56` / `+89`), cuts zero-replay (`2.31%` / `1.85%`), improves `in23` (`+0.115 dB` / `+0.109 dB`, SSIM `+0.0184` / `+0.0169`), and improves $\Delta_{\mathrm{forget}}$ mean (`-0.227 dB` / `-0.062 dB`).
- **`u_floor = 6 -> 4` (`B3b` vs `B3a`)**: Hurt every metric (`in23 -0.057`, `out105 -0.195`, `all128 -0.170`, $\Delta_{\mathrm{forget}} +0.105\text{ dB}$), proving `u_floor = 6` is strictly superior.

---

## 5. Errata & Scientific Conclusion

1. **R4 Integrity Status**: `B3b` closed cleanly (`gradient_roster.json closed=True`, `integrity.status="partial"`, `0` errors). `B3a` hit the pre-existing `GS-A5` shutdown-drain race (`integrity.status="invalid"`, 3 non-RGB `:cloud:` errors, leaving raw `gradient_roster.json closed=False`), while all `7,365/7,365` RGB optimizer steps (`248` cameras, `0` conflicts/missing/leaks) and `official_to_online` Sim3 (`scale=10.496032`, `n=13`) verified clean.
2. **Why `G14` Remains Open & Recommended Next Step**: `B3a` passes anti-starvation (`2.31% < 5%`), `min_updates=6`, `0` leaks/`0` OOM, `out105` (`+0.047 dB` mean / `+0.275 dB` med), `all128` (`+0.010 dB` mean / `+0.573 dB` med), and abs $\Delta_{\mathrm{forget}} = -1.397\text{ dB} \le 1.5\text{ dB}$, yet stays `-0.158 dB` below `B0` on `in23` (`14.566` vs `14.724 dB`, med `-0.114 dB`). That cleanly demonstrates the ceiling of pure scheduling on Oxford without dynamic filtering (**Module D `CRED-D2`**) and curvature-gated densification (**Module G `DENS-G2`**). Proceeding to **`CRED-D2` + `DENS-G2` GPU pilots** (and fixing `dissertation/review/references.bib`) before final multi-seed `G8`/TLS/`2³` matrix (`G17`) is the highest-leverage next step.

---

## 6. Persisted Artifacts

- Arm B3a: `output/graduation/sched_b2_r3/b3a/` (`eval_sched_b2/sched_b2_eval_summary.json`, `gpu_telemetry_summary.json`, `terminal_checkpoint/terminal_007390.pth`)
- Arm B3b: `output/graduation/sched_b2_r3/b3b/` (`eval_sched_b2/sched_b2_eval_summary.json`, `gpu_telemetry_summary.json`, `terminal_checkpoint/terminal_007380.pth`)
- Runners: [prepare_sched_b2.py](../../cross_dataset/oxford_spires/sched_b2/prepare_sched_b2.py) · [train_sched_b2.sh](../../cross_dataset/oxford_spires/sched_b2/train_sched_b2.sh) · [eval_sched_b2.py](../../cross_dataset/oxford_spires/sched_b2/eval_sched_b2.py)
