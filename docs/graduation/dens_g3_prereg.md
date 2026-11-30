# DENS-G3 — Pre-registration: Recovering Oxford Held-Out NVS while Retaining Equal-Budget TLS Geometry Gains

- **Experiment ID**: `DENS-G3` (Phase A Follow-Up to `DENS-G2`, mapped to [goal_tree.md](../../research/goal_tree.md) row `G16` / Innovation III / Module G)
- **Architect Landing Note**: [dens_g3_landing.md](../arch/dens_g3_landing.md)
- **Dossier**: [DENS-G3/meta.md](../../research/experiments/closed/DENS-G3/meta.md)
- **Upstream Round**: [dens_g2_report.md](dens_g2_report.md) · [dens_g2_review.md](dens_g2_review.md) (`ACCEPT WITH ERRATA`, `G16` open)
- **Date (UTC)**: 2026-11-27
- **Status**: **`active`** (Phase A user-approved; pure-CPU sweep & parameter lock complete; GPU runs execute via `@sched-b2` after Freeze Gate F1).

---

## 1. Goal & Hypothesis

- **Goal (`G16`)**: Eliminate the `-0.261` to `-0.708 dB` Oxford `in23` PSNR trade-off observed in `DENS-G2` while retaining Module G's equal-budget 360 s TLS surface geometry improvements (`acc -13.9%` to `-29.3%`, `chamfer -10.44%` on `bdg`) and strict fixed-`N` / VRAM / latency / zero-leakage invariants on the RTX 3060 Laptop 6 GB emulated profile.
- **Root-Cause Hypothesis**:
  1. Relaxing the curvature-bounded init scale parameters from `(e_tol_m=0.02, r_max_m=0.20)` to **`(e_tol_m=0.035, r_max_m=0.50)`** restores flat background/sky/foliage surfel area coverage on unbounded Oxford views (`Q1` area retained `78.21% -> 100.00%`, overall coverage `53.05% -> 75.54%`) while keeping full-population kNN `e_geom > 0.05 m` at **`0.000%`** (`27.53% -> 0.000%`).
  2. Gating curvature/anisotropy splits by minimum photometric gradient **`split_require_grad_ratio = 0.5`** (`eff_grad >= 0.5 * grad_base`) suppresses `100%` of zero- and low-gradient background split storms (`332,175 -> 70,608` splits on frozen Oxford, `-78.74%`; `30,648 -> 11,822` on D01, `-61.43%`), preserving `max_gaussians` budget headroom for actively optimized photometric surfaces.

---

## 2. Pure-CPU Offline Sweep & Locked Parameter Decision

Executed on frozen CPU checkpoints (`CUDA_VISIBLE_DEVICES=""`, wall `42.62 s`): Oxford (`terminal_009657.pth`, `N=644,947`, `R=0.60 m`, `extent=15.0`) and M3DGR D01 (`terminal_004462.pth`, `N=305,129`, `R=0.25 m`, `extent=4.0`).

| Dataset | Config `(e_tol, r_max, split_grad_ratio)` | `k16 e>0.05m` ↓ | `r_init` med / P95 (m) | `Q1` / All Area Retained ↑ | `G5` Slope (`2/3`) ↑ | `G5` `E_bound` $\Delta$ ↓ | `G5 Q3` `e>0.05m` (`med m`) ↓ | Total Splits (`0`-grad / low-grad) |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| **Oxford** | `G1_raw` (unmodified ckpt) | `27.53%` | `0.1735 / 0.2500` | `100.0% / 100.0%` | `0.296008` | `0.00%` (`15.1814`) | `3.735%` | `11,256` *(legacy grad-only)* |
| **Oxford** | `DENS-G2` `(0.02, 0.20, 0.0)` | **`0.000%`** | `0.1201 / 0.2000` | `78.21% / 53.05%` | `0.564204` | `-11.42%` (`13.4474`) | `0.0000% (0.00794)` | `332,175` (`6,383 / 235,003`) |
| **Oxford** | `Cand B` `(0.030, 0.45, 0.5)` | **`0.000%`** | `0.1378 / 0.2424` | `100.00% / 70.40%` | `0.564204` | `-11.42%` (`13.4474`) | `0.1599% (0.01074)` | `78,986` (`0 / 0`, `-76.2%`) |
| **Oxford** | **`DENS-G3` LOCKED `(0.035, 0.50, 0.5)`** | **`0.000%`** | **`0.1442 / 0.2468`** | **`100.00% / 75.54%`** | **`0.564204`** | **`-11.42%`** (`13.4474`) | `0.2512% (0.01175)` | **`70,608` (`0 / 0`, `-78.7%`)** |
| **D01** | `G1_raw` (unmodified ckpt) | `3.16%` | `0.0177 / 0.1483` | `100.0% / 100.0%` | `1.035876` | `0.00%` (`1.9191`) | `0.151%` | `5,455` *(legacy grad-only)* |
| **D01** | `DENS-G2` `(0.02, 0.20, 0.0)` | **`0.000%`** | `0.0177 / 0.0966` | `80.18% / 65.52%` | `1.045772` | `-8.27%` (`1.7604`) | `0.0000% (0.00079)` | `30,648` (`1,911 / 15,683`) |
| **D01** | `Cand B` `(0.030, 0.45, 0.5)` | **`0.000%`** | `0.0177 / 0.1104` | `88.46% / 74.17%` | `1.045772` | `-8.27%` (`1.7604`) | `0.0000% (0.00079)` | `12,650` (`0 / 0`, `-58.7%`) |
| **D01** | **`DENS-G3` LOCKED `(0.035, 0.50, 0.5)`** | **`0.000%`** | **`0.0177 / 0.1158`** | **`90.93% / 77.24%`** | **`1.045772`** | **`-8.27%`** (`1.7604`) | `0.0493% (0.00079)` | **`11,822` (`0 / 0`, `-61.4%`)** |

**Lock Rationale**: `(0.035, 0.50, 0.5)` strictly improves surface area retention over `(0.030, 0.45, 0.5)` (`+5.14 pp` Oxford, `+3.07 pp` D01) and suppresses more background split volume (`-78.74%` Oxford / `-61.43%` D01, `0` zero/low-grad splits) while maintaining `0.000%` kNN `e_geom > 0.05 m`, identical equal-`N` Hölder slope / `E_bound` gains, and a `14.9×` reduction in decoupled `Q3 e_geom > 0.05 m` (`3.735% -> 0.2512%`).

---

## 3. Paired Online GPU Arms (Oxford-Spires `360 s @ 1.0x`, `seed=1`, RTX 3060 6 GB `external_hw_lock`)

All arms run under identical `100.0 W / 1455 MHz` hardware lock, `6144 MiB` VRAM cap, `oxford_guard.py`, `b1_leak_watchdog.py` (`0` leaks), zero post-replay offline training, and official 360 s TLS geometry evaluation:

| Arm | Flags | Paired Baseline / Comparison | Purpose |
| --- | --- | --- | --- |
| **`g3_g`** (`B0 + DENS-G3`) | `--dens_g2_mode full --dens_g2_credibility_source uniform --dens_g2_e_tol_m 0.035 --dens_g2_r_max_m 0.50 --dens_g2_split_grad_ratio 0.5 --dens_g2_max_gaussians 613056` | `b0_r2` (incl. `A0` `b0_r2_measured` TLS) & `g1` (`DENS-G2`) | Isolated Module G NVS recovery vs equal-budget TLS retention |
| **`g3_bg`** (`B3a + DENS-G3`) | Same locked `DENS-G3` tuple with `--dens_g2_max_gaussians 593098` on `B3a` | `b3a` & `bg` (`DENS-G2`) | Module B+G interaction under `593k` cap |
| **`g3_bdg`** (`B3a + CRED-D3 + DENS-G3`) | Locked `DENS-G3` (`--dens_g2_credibility_source module_d --dens_g2_max_gaussians 593098`) + `CRED-D3` (`fast_dis`) on `B3a` | `b3a`, `bd`, & `bdg` (`DENS-G2`) | Full 3-module synergy for Freeze Gate F1 |

---

## 4. Primary Metrics, Pass Criteria & Truthful Boundaries

1. **DEC-014 Held-Out NVS Recovery (`in23` primary; `out105` & `all128` reported alongside; zero post-replay offline training)**:
   - Recover `in23` mean PSNR to **`>= paired_baseline - 0.10 dB`** (target `>= paired_baseline`), closing the `-0.261` (`g1`) / `-0.392` (`bg`) / `-0.708 dB` (`bdg`) `DENS-G2` PSNR gap while keeping or improving `all128` LPIPS and $\Delta_{\mathrm{forget}}$ P90.
2. **Equal-`N` / Equal-Budget 360 s TLS Geometry Retention**:
   - Retain **`>= 10%`** equal-budget TLS accuracy/Chamfer error reduction on `g3_bdg` vs `b3a` (and positive/non-degraded `F1@0.10m` & `chamfer` vs `b0_r2_measured` on `g3_g` and vs `b3a` on `g3_bg`) at terminal `N <= max_gaussians`.
3. **Efficiency, Overhead & Safety**:
   - Pure-CPU Module G 4-hook overhead **`P95 <= 15.0 ms`** (verified `<= 7.99 ms`);
   - Online `iter/s` drop **`<= 15%`** vs paired baseline, `torch_reserved <= 4.5 GB` (`0` OOM under `6144 MiB` cap), `b1_leak_watchdog = 0`, `N_term <= max_gaussians`.
4. **Explicit `not_measured` Scope Boundary**:
   - Stage 2 M3DGR D01 post-occlusion ghosting (`-30%` target) remains strictly **`not_measured`** on Oxford (zero motion labels; `/media/zcyf/新加卷` unmounted / `Dynamic01.bag` absent on this host).

---

## 5. Hard Stop Rules

- Any `b1_leak_watchdog` leakage (`> 0` leaks);
- Peak GPU VRAM `> 4.5 GB` or CUDA OOM under the `6144 MiB` cap;
- Median `iter/s` drop `> 15%` vs paired baseline;
- `N_term > max_gaussians` budget violation;
- Failure in `scripts/dens_g2_test.py` (`8/8`) or `scripts/dens_g1_test.py` (`7/7`).
