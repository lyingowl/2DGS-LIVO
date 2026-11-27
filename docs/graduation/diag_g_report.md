# DIAG-G Diagnostic Report — Surfel Scale, Anisotropy, Curvature–Density Coupling & Lifecycle Churn

- **Experiment ID**: `DIAG-G` (Step Card `G16` in [goal_tree.md](../../research/goal_tree.md))
- **Pre-registration**: [diag_g_prereg.md](diag_g_prereg.md)
- **Architect Landing / Checkpoint**: [diag_g_landing.md](../arch/diag_g_landing.md) | [diag_g_checkpoint.md](../arch/diag_g_checkpoint.md)
- **Execution Timestamp**: `2026-11-23T12:22:06Z` (wall `15.645 s`, exit `0`)
- **Command**: `CUDA_VISIBLE_DEVICES="" /home/zcyf/anaconda3/envs/gs_env/bin/python output/graduation/diag_g/run_diag_g.py`
- **Artifacts**:
  - [run_diag_g.py](../../output/graduation/diag_g/run_diag_g.py)
  - [diag_g_results.json](../../output/graduation/diag_g/diag_g_results.json) (schema `diag-g-results-v2`, `3503` lines)
  - [diag_g_summary.csv](../../output/graduation/diag_g/diag_g_summary.csv) (`18` lines: `1` header + `17` data rows)

---

## 1. Executive Summary

`DIAG-G` audited offline terminal `.pth`/`.ply` surfel checkpoints and lifecycle logs (`clamp`, `prune`, `merge`) across **D01 (`a6_qc`, indoor dynamic)** and **Oxford-Spires (`OXF-FULL-B1-R4`, outdoor large-scale)** under strict `0 GPU training, 0 ROS master, 0 core SLAM edits` isolation. Four structural mechanisms were established:

1. **Oxford severe curvature–density under-allocation (decoupled from $k$-NN artifact)**: Under decoupled fixed-radius neighborhood auditing (`R = 0.60 m`, `50k` centers, `98.38%` valid), Oxford exhibits an empirical log-log density–curvature scaling slope of **`0.304215`** ($r = 0.193875$) — less than half the theoretical optimal slope **`2/3` (`0.666667`)** derived in [thesis_innovation_and_targets_20261122.md](../../dissertation/thesis_innovation_and_targets_20261122.md) (§4.1–§4.5). Across curvature tertiles `Q1 -> Q2 -> Q3`, Oxford median local density rises then *drops* (`52.17 -> 85.77 -> 80.46 /m^2`), `actual_over_optimal_density_ratio` falls to `0.7441` at `Q3`, and high-curvature `e_geom > 0.05 m` at `Q3` reaches `8.21%` at `R = 0.60 m` and `31.66%` at `R = 0.40 m` (overall valid-center rates `2.74%` and `14.61%`, vs `27.53%` across the full `k = 16` population).
2. **Oxford scale saturation & massive densify-prune churn**: Oxford suffers `1,544,746` initial extend birth clamps (up to `38.9860 m` before clamping) and `20,536,626` per-step clamp hits (`max_before = 0.375 m -> max_after = 0.25 m`). At `terminal_009657.pth` (`N = 644,947`), `61.79%` of all surfels saturate at `r_max >= 0.1499 m` (median `0.173523 m`, `>= 0.2499 m` `8.78%`; strict float32 `>= 0.25 m` `6.72%`), `30.96%` have `opacity < 0.1` (note: confounded by an `opacity_reset` to `0.1` at `iter = 9600`, only `57` iterations before terminal checkpoint), `1,352,663` surfels were historically opacity-pruned (`> 2×` terminal map size), and `98.30%` of candidate merge pairs (`1,992,357 / 2,026,842`) were rejected on size (`reject_size`).
3. **D01 dynamic-box cone extreme anisotropy & half surface density**: Even though projecting 2D YOLO boxes (`47 / 82` training cameras) sweeps static background walls inside the frustum cone, surfels hit in `>= 3` boxed views (`38.63%`, `117,881` surfels) exhibit nearly **`2×` the extreme anisotropy rate** (`aniso > 4`: `11.35%` vs `5.93%` static-in-boxed-FOV; `p99`: `10.7632` vs `7.0665`) and roughly **half the local surface density** (`628.91` vs `1,221.81 /m^2`).
4. **D01 unprojected `extend` birth ghosts**: `3.80%` of terminal D01 surfels (`11,607`) lie completely outside all training camera frustums and remain stranded near initialization (`r_max` median `0.150000 m`, `>= 0.1499 m` `74.02%`, `aniso` median `1.0000`, `opacity < 0.1` **`87.62%`**, `28.5%` with zero accumulated gradient denominator).

---

## 2. Methodological Catch: Removing $k$-NN Density–Curvature Coupling

On the initial `DIAG-G` (`v1`) pass, computing both local surface density $\hat\rho_k = k / (\pi R_k^2)$ and PCA curvature proxy $\hat\kappa_{\mathrm{geom}} = \sqrt{\lambda_1} / \lambda_3$ over the same adaptive $k=16$ k-NN ball introduces shared $R_k^{-2}$ variance coupling (inflating Pearson correlation directly measured on `terminal_004462.pth` to $r = 0.813948$, `slope = 1.047271`, `n = 305,129`, not serialized into `diag-g-results-v2`, and masking Oxford's true allocation deficit). In `diag-g-results-v2`, `run_diag_g.py` therefore runs **two complementary estimators**:
- **Full-population $k=16$ k-NN**: Exact population census of scale (`r_max`), anisotropy (`r_max / r_min`), opacity, tangent-plane residual (`e_geom`), positional gradient (`pos_grad`), and global strata.
- **Decoupled fixed-radius ball (`50,000` sampled query centers)**: Independent radius $R$ fixed across all query centers (`R = 0.25 m` and `0.15 m` on D01; `R = 0.60 m` and `0.40 m` on Oxford) removes $R_k^{-2}$ coupling so log-log regression between $\log \hat\rho_R$ and $\log \hat\kappa_R$ directly tests the theoretical optimal density exponent $\alpha^* = 2/3$ ($n^*(\mathbf x) \propto (W \kappa^2)^{1/3}$).

---

## 3. Oxford-Spires (`OXF-FULL-B1-R4`) Geometry & Allocation Deficit

### 3.1 Full-Population Terminal & Intermediate Census (`k = 16` k-NN)

| Checkpoint | `N` | `r_max` mean / med / p90 (m) | `r_max >= 0.1499m` | `aniso` mean / med / p90 / `>4` | `opacity` mean / med / `<0.1` | `e_geom` med / p90 (m) | `e_geom > 0.05m` / `>0.10m` |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| `OXF_iter5000_ply` (`iteration_5000/point_cloud.ply`) | `401,709` | `0.162859 / 0.159234 / —` | `—` | `—` | `0.3505 / 0.2938 / —` | `0.023110 / 0.068770` | `18.82% / 3.68%` |
| `OXF` terminal (`terminal_009657.pth`, `iter=9657`) | `644,947` | `0.171664 / 0.173523 / 0.249632` | `61.79%` (`>=0.2499m`: `8.78%`, `>=0.25m`: `6.72%`) | `3.6498 / 1.6668 / 6.2126 / 18.32%` | `0.3024 / 0.2507 / 30.96%` (`>=0.9`: `0.97%`)* | `0.029244 / 0.085618` (mean `0.039534`) | `27.53% / 6.60%` |

*\*Note on Oxford terminal opacity: `OXF/model/prune_log.csv` shows an `opacity_reset` (`reset_value = 0.1`) occurred at `iter = 9600` (`57` steps before `terminal_009657.pth`), which contributes to the `30.96%` `opacity < 0.1` fraction (`iter 5000`, `200` steps after the `iter = 4800` reset, had mean `0.3505` / med `0.2938`).*

Additional Oxford terminal population indicators (`N = 644,947`):
- Median `kappa_geom = 2.3028 m^-1`; median `density = 60.09 /m^2`.
- Positional gradient `pos_grad` median `1.073135e-05`; only `2.32%` (`0.023156`) exceed standard densify gradient threshold `2e-4`.
- Stratified across full-population $k=16$ curvature tertiles `Q1 / Q2 / Q3` (`214,982 / 214,983 / 214,982`):
  - `r_max` median: `0.200731 -> 0.175451 -> 0.146946 m`
  - `aniso` median: `1.3431 -> 1.6828 -> 2.3980`
  - `opacity` median: `0.2848 -> 0.2700 -> 0.2049` (`opacity < 0.1`: `29.91% -> 29.85% -> 33.10%`)
  - `e_geom` median: `0.016726 -> 0.035026 -> 0.049003 m`; `e_geom` p90: `0.037736 -> 0.072306 -> 0.123386 m`

### 3.2 Decoupled Fixed-Radius Curvature–Density Scaling (`50,000` Centers)

| Fixed Radius | Valid Centers | Empirical Slope (Target `2/3 = 0.666667`) | Pearson $r$ | Curvature Tertiles (`N`: Q1 / Q2 / Q3) | Median Density (`/m^2`) Q1 / Q2 / Q3 | Median `actual / optimal` Ratio Q1 / Q2 / Q3 | `e_geom > 0.05 m` Q1 / Q2 / Q3 |
| --- | ---: | ---: | ---: | --- | ---: | ---: | ---: |
| `R = 0.60 m` | `49,192` (`98.38%`) | **`0.304215`** | `0.193875` | `16,397 / 16,398 / 16,397` | `52.17 / 85.77 / 80.46` | `0.9948 / 1.0805 / 0.7441` | `0.0% / 0.0% / 8.21%` |
| `R = 0.40 m` | `46,265` (`92.53%`) | **`0.439630`** | `0.319642` | — | `51.73 / 83.56 / 85.55` | `0.9579 / 1.0100 / 0.7963` | `0.0% / 12.18% / 31.66%` |

At `R = 0.60 m`, `aniso` median climbs across curvature tertiles (`1.4312 / 1.8397 / 1.8680`), `opacity` drops (`0.2581 / 0.2566 / 0.2241`), and tangent-plane residual `e_geom` median doubles from flat `Q1` (`0.009198 m`) through `Q2` (`0.013533 m`) to high-curvature `Q3` (`0.019661 m`), confirming monotonic under-refinement on curved outdoor structures while flat regions remain relatively over-populated (`actual/optimal` near `1.0`).

---

## 4. D01 (`a6_qc`, `terminal_004462.pth`) Indoor Structure, Dynamic Cones & Unprojected Ghosts

### 4.1 Overall Population & Decoupled Scaling (`N = 305,129`, `iter = 4462`)

- **Overall `k = 16` summary**:
  - `r_max`: mean `0.033204 m`, median `0.017678 m`, p90 `0.079419 m`, p99 `0.194525 m`, `>= 0.1499 m` `4.91%`.
  - `aniso`: mean `2.1409`, median `1.6122`, p90 `3.6992`.
  - `opacity`: mean `0.6243`, median `0.7846`, `< 0.1` `14.22%`, `>= 0.9` `44.10%`.
  - Geometry & gradients: `kappa_geom` median `11.3689 m^-1`, `density` median `805.12 /m^2`, `e_geom` median `0.002112 m` (`p90 = 0.015058 m`, `> 0.05 m` `3.16%`, `> 0.10 m` `1.18%`), `frac_grad_denom_gt_0 = 98.91%`, `pos_grad` median `4.672760e-05` (`>= 2e-4`: `13.52%`).
- **`k = 16` tertiles `Q1 / Q2 / Q3` (`101,710 / 101,709 / 101,710`)**:
  - `r_max` mean: `0.055634 / 0.025796 / 0.018181 m` (med `0.027857 / 0.017401 / 0.015057 m`; p90 `0.150000 / 0.047984 / 0.026607 m`).
  - `opacity < 0.1`: `20.23% / 10.91% / 11.51%`.
  - `grad >= 2e-4`: `11.42% / 13.22% / 15.85%`.
- **Decoupled fixed-radius (`50,000` centers)**:
  - `R = 0.25 m` (`49,534` valid = `99.07%`): empirical slope **`1.031833`** ($r = 0.456566$, vs coupled $k$-NN $r = 0.813948$); Q1/Q2/Q3 (`16,511 / 16,512 / 16,511`) median density `886.17 / 1,471.86 / 1,726.51 /m^2`, `actual_over_optimal_density_ratio` median `0.5794 / 0.7662 / 0.7480`, `e_geom > 0.05 m` `2.00% / 1.80% / 1.67%`.
  - `R = 0.15 m` (`46,323` valid = `92.65%`): empirical slope **`1.107405`** ($r = 0.397357$); Q1/Q2/Q3 median density `707.36 / 1,315.68 / 1,598.62 /m^2`, `actual_over_optimal_density_ratio` median `0.5266 / 0.7682 / 0.7882`.
  - Contrast with Oxford: D01's fixed-radius slope exceeds `2/3`, confirming that dense indoor camera supervision drives over-superlinear allocation in curved corners once camera coverage is present.

### 4.2 Dynamic Pedestrian Cone & Out-of-FOV Ghosts (`82` Train Cameras, `47` with YOLO Boxes)

| Spatial / Cone Stratum | Count (`%` of `305,129`) | `r_max` mean / med (m) | `aniso` mean / med / p90 / p99 | `aniso > 4` | `opacity` mean / med | Median Density (`/m^2`) | `pos_grad` med / `>= 2e-4` |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| `dyn_cone_ge1_hit` | `201,058` (`65.89%`) | `0.029142 / 0.017704` | `2.2815 / 1.6877 / 4.0141 / —` | `10.08%` | `0.6434 / 0.8272` | `740.38` | `—` |
| `dyn_cone_ge3_hits` | `117,881` (`38.63%`) | `0.030102 / 0.018536` | `2.3725 / 1.7153 / 4.2545 / 10.7632` | **`11.35%`** | `0.6508 / 0.8463` | **`628.91`** | `4.866e-5 / 12.02%` |
| `static_in_boxed_cam_fov_0_box_hits` | `75,145` (`24.63%`) | `0.026819 / 0.016392` | `1.9839 / 1.5788 / 3.2877 / 7.0665` | `5.93%` | `0.6308 / 0.7942` | `1,221.81` | `4.955e-5 / 15.30%` |
| `static_in_any_cam_fov_0_box_hits` | `92,464` (`30.30%`) | `—` | `1.9649 / 1.5736 / — / —` | `5.61%` | `—` | `1,222.72` | `—` |
| `outside_all_train_cam_fov` | `11,607` (`3.80%`) | `0.140787 / 0.150000` (`>=0.1499m`: `74.02%`) | `— / 1.0000 / — / —` | `—` | `0.1724 / 0.1000` (`<0.1`: **`87.62%`**) | `—` | `0.0 / —` (`denom>0`: `71.50%`) |

Notice for `outside_all_train_cam_fov`: `grad_denom > 0` is `71.50%` (median `0.0`), showing `11,607` LiDAR-extended surfels that fall outside all retained training frustums and accumulate as diffuse, unoptimized low-opacity (`< 0.1`: `87.62%`) birth disks.

**Methodological caveat on `dyn_cone_*` dilution**: Projecting 2D YOLO bounding boxes from `semantic_detections.json` into 3D frustum cones without foreground depth/occlusion culling includes static background walls and floors behind transient pedestrians inside `dyn_cone_*`. Consequently, `dyn_cone_*` measures a mixture of dynamic foreground ghosts and static background walls; even under this conservative dilution, extreme elongation (`aniso > 4`: `11.35%` vs `5.93%`) doubles and median density halves (`628.91` vs `1,221.81 /m^2`).

---

## 5. Lifecycle Churn Comparison (`clamp`, `prune`, `merge` Logs)

| Lifecycle Channel | D01 (`a6_qc`, `iter=4462`, `N=305,129`) | Oxford-Spires (`OXF-FULL-B1-R4`, `iter=9657`, `N=644,947`) |
| --- | --- | --- |
| `clamp` (bootstrap) | `311` hits (`max_before = 0.9932 m`) | `1,195` hits (`max_before = 7.2184 m`) |
| `clamp` (extend) | `634` events / `64,658` hits (`max_before = 22.6240 m`) | `1,600` events / `1,544,746` hits (`max_before = 38.9860 m`) |
| `clamp` (per-step) | `4,368` events / `114,302` hits (`max_before = 0.375 m -> max_after = 0.25 m`) | `9,558` events / `20,536,626` hit rows (`max_before = 0.375 m -> max_after = 0.25 m`) |
| `prune` events / clone / split / opacity prune | `14` `densify_and_prune` (`0` `opacity_reset`); `136,434` clone; `490,554` split (`245,277` parents); `131,573` opacity pruned | `35` rows (`33` `densify_and_prune` + `2` `opacity_reset` at `iter = 4800, 9600`; `last_iter = 9600` is an `opacity_reset` with `last_n_after = 637,374`); `114,407` clone; `746,008` split (`373,004` parents); **`1,352,663`** opacity pruned |
| `merge` events / tested / `reject_size` / merged / removed / net | `2` events; `250,844` tested; `224,520` `reject_size` (`89.51%`); `26,260` merged; `58,943` removed (`net_removed = 32,683`) | `6` events; `2,026,842` tested; **`1,992,357` `reject_size` (`98.30%`)**; `34,456` merged; `72,541` removed (`net_removed = 38,085`) |

---

## 6. Gate Implications for Track A/B/C Research

1. **Supports `G16` / Ch.4 adaptive scale & curvature-driven densification**: Oxford's flat density–curvature scaling (`slope = 0.304215`, Q3 density drop to `80.46 /m^2`, `27.53%` $k=16$ `e_geom > 0.05 m`, `20.54M` step clamps, and `1.35M` opacity prunes) directly motivates replacing uniform `0.25 m` scale saturation and fixed `grad >= 2e-4` thresholds with curvature-guided capacity allocation and scale-aware pruning/clamping.
2. **Supports view-frustum / dynamic-ghost filtering**: D01's `11,607` unprojected extend ghosts and `2×` `aniso > 4` rate in pedestrian cones demonstrate why unobserved `extend` spawns should wait for multi-view projection and why dynamic transients warp static surfels if unmasked.
