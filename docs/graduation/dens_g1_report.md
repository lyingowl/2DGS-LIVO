# DENS-G1 Report — Module-G Adaptive Densification, Equal-Budget Curvature Reallocation & 5-Arm Frozen Benchmark

- **Experiment ID**: `DENS-G1` (Phase 2 Round 3, mapped to [goal_tree.md](../../research/goal_tree.md) row `G16`, Innovation III / Module G)
- **Pre-registration**: [dens_g1_prereg.md](dens_g1_prereg.md)
- **Architect Landing / Checkpoint**: [dens_g1_landing.md](../arch/dens_g1_landing.md) | [dens_g1_checkpoint.md](../arch/dens_g1_checkpoint.md)
- **Implementation**: [utils/dens_adaptive.py](../../utils/dens_adaptive.py) (`max_fn_len = 61 <= 150`, `0` `torch`/CUDA/ROS imports, `0` core SLAM edits)
- **Unit Suite**: [scripts/dens_g1_test.py](../../scripts/dens_g1_test.py) (`6/6` PASS)
- **Benchmark Script & Outputs**: [run_dens_g1_bench.py](../../output/graduation/dens_g1/run_dens_g1_bench.py) (`CUDA_VISIBLE_DEVICES=""`, `2026-11-24T02:54:36Z`, wall `47.893 s`, exit `0`):
  - [dens_g1_results.json](../../output/graduation/dens_g1/dens_g1_results.json) (schema `dens-g1-results-v1`)
  - [oxf_dens_ablation.csv](../../output/graduation/dens_g1/oxf_dens_ablation.csv)
  - [d01_dens_ablation.csv](../../output/graduation/dens_g1/d01_dens_ablation.csv)

---

## 1. Executive Summary

`DENS-G1` implemented Module G in standalone pure-CPU [utils/dens_adaptive.py](../../utils/dens_adaptive.py) (`train_slam.py` `Δ lines = 0`, `Δ flags = 0`), verified all 6 mathematical/algorithmic invariants, anchored strictly to `DIAG-G` on frozen Oxford (`terminal_009657.pth`, `N = 644,947`) and D01 (`terminal_004462.pth`, `N = 305,129` + `82` cameras), and evaluated 5 ablation arms (`G1..G5`):

1. **Exact `DIAG-G` anchors (`G1_Baseline_Current`)**: Reproduces Oxford `R=0.60 m` decoupled slope **`0.304215`** ($r = 0.193875$), `k=16` `e_geom > 0.05 m = 27.53%` (`0.275322`), `r_max >= 0.1499 m = 61.79%`, and D01 `11,607` (`3.80%`) out-of-FOV unprojected ghosts under the `15.0 m` `DIAG-G` frustum bound.
2. **Curvature-bounded scale initialization removes `> 5 cm` tangent blowups (`G2`)**: Enforcing $r_{\mathrm{curv}} = \sqrt{2 e_{\mathrm{tol}} / \max(\hat\kappa, \kappa_{\min})}$ (`e_tol = 0.02 m`, `[0.005, 0.20]`) drops full-population `k=16` `e_geom > 0.05 m` from **`27.53% -> 0.00%`** on Oxford and **`3.16% -> 0.00%`** on D01, cuts `r_max >= 0.1499 m` saturation **`61.79% -> 27.49%`** (Oxford) and **`4.91% -> 2.38%`** (D01), and reduces decoupled `Q3 e_geom > 0.05m` from **`3.63% -> 0.024%`** on Oxford (`Q3` median `0.01931 -> 0.00854 m`) and **`0.357% -> 0.0061%`** on D01.
3. **Equal-`N` Hölder reallocation nearly doubles Oxford curvature–density slope (`G3` & `G5`)**: Strictly conserving total surfel count (`644,947` Oxford, `62,031` = `9.62%` slots shifted from redundant flat-`Q1` pairs to highest-deficit curved regions; `305,129` D01, `9,276` slots), Oxford's decoupled `R=0.60 m` slope climbs from **`0.304215 -> 0.575782`** ($+89.3\%$, reaching `86.4%` of theoretical `2/3`; $r$: `0.1939 -> 0.3670`), flat `Q1` density drops `52.17 -> 37.14 /m^2` while curved `Q3` rises `80.46 -> 86.65 /m^2` (`Q3` actual/optimal ratio `0.7441 -> 0.7903`), and weighted squared error bound `E_bound` falls **`-12.09%`** (`65.0486 -> 57.1813`, exact `-12.0944%` Oxford) and **`-9.14%`** (`7.9989 -> 7.2676`, `-9.1426%` D01) at zero extra Gaussians. Full `G5_DensG1_Full` retains `k=16 e_geom > 0.05m = 0.00%`, `r_max >= 0.1499m = 21.82%` (Oxford) / `2.22%` (D01), and `Q3` `e_geom_med = 0.00665 m` (`0.0165% > 0.05m`).
4. **Frustum extend filter & dynamic-cone gating (`G4`)**: Over D01's `82` training cameras, `filter_extend_spawn_points` eliminates **`11,607 / 11,607` (`100%`)** unprojected birth ghosts (`3.804%` of map), admits `287,178` static FoV points (`mean_cred >= 0.55`), and quarantines `6,344` dynamic-cone spawns (`mean_cred < 0.55`); `select_gated_clone_split_masks` (`tau_static_densify = 0.65`) blocks **`1,624 -> 0` (`-100%`)** dynamic-cone densify triggers and **`2,579 -> 0` (`-100%`)** out-of-FOV triggers, plus `3,983` borderline triggers (`0.55 <= mean_cred < 0.65`), retaining `57,819 / 61,802` (`93.56%`) high-confidence static-FoV triggers.
5. **CPU overhead & epistemic boundary**: Online hooks run fast on CPU (`init_scales_2k`: `mean 10.06 ms, P95 15.013 ms`, amortized on extend; `gated_clone_split_305k`: `3.27 / 3.94 ms` every 100–200 steps; `fov_filter_2k_x_32cams`: `1.93 / 2.06 ms`). Real online 2DGS GPU PSNR/SSIM/LPIPS and TLS surface accuracy/F1 remain **`not_measured`** until Phase 2 GPU round `DENS-G2`.

---

## 2. Unit & Invariant Test Results (`scripts/dens_g1_test.py`)

Command: `CUDA_VISIBLE_DEVICES="" /home/zcyf/anaconda3/envs/gs_env/bin/python scripts/dens_g1_test.py` (exit `0`):

| Test Case | Verified Invariants | Observed Result |
| --- | --- | --- |
| `test_zero_cuda_ros_imports` | `utils/dens_adaptive.py` has 0 `torch`/CUDA/ROS imports; AST max fn `<= 150` | PASS (`max_fn_len = 61`) |
| `test_curvature_adaptive_init_scale_error_bound` | Plane vs `rad=0.10m` cylinder (`e_tol=0.01m`): shrinks `r_init` on curve while keeping unclamped $e_{\mathrm{geom}} \le e_{\mathrm{tol}}$ | PASS (`r_plane=0.1500, r_cyl=0.0730`) |
| `test_holder_variational_optimality_and_slope` | Uniform-weight `2/3` log-log slope & strict $E(n^*) < E(n_{\text{unif}})$ under exact budget sum | PASS (`slope=0.666667`, `E_opt/E_unif=0.6239`) |
| `test_credibility_and_curvature_gated_densify` | Dynamic (`cred=0.20`) & occluded (`vis=0`) blocked; static flat cloned & curved under-resolved boosted-split | PASS |
| `test_extend_frustum_filter_and_delayed_fusion_quarantine` | Static FoV admit vs behind-cam reject vs dynamic quarantine; `confirm_hits >= 2` promotion & `max_age` expiry | PASS |
| `test_flat_region_merge_and_occlusion_release_tracker` | Relaxed scale merge on verified flat coplanar group only; E1 release priority strictly on re-observed occluded pixels | PASS |

---

## 3. 5-Arm Offline Benchmark Comparison

### 3.1 Oxford-Spires (`OXF-FULL-B1-R4`, `N = 644,947`, Decoupled Ball `R = 0.60 m`)

| Arm (`total_n` conserved) | `k16` `e>0.05m` | `k16` `r>=0.1499m` | Slope (`2/3=0.6667`) | Pearson $r$ | `Q1` / `Q3` Med Dens (`/m^2`) | `Q3` Act/Opt | `Q3` `e>0.05m` (`med m`) | `E_bound` (`Act/Opt`) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| `G1_Baseline_Current` | `27.53%` | `61.79%` | `0.304215` | `0.1939` | `52.17 / 80.46` | `0.7441` | `3.635% (0.01931)` | `65.05 (8.980)` |
| `G2_CurvAdaptiveInitScale` | **`0.00%`** | `27.49%` | `0.304215` | `0.1939` | `52.17 / 80.46` | `0.7441` | `0.024% (0.00854)` | `65.05 (8.980)` |
| `G3_CurvOptimalBudgetRealloc` (`62,031` slots) | `—` | `—` | **`0.575782`** | **`0.3670`** | `37.14 /` **`86.65`** | **`0.7903`** | `0.785% (0.01517)` | **`57.18 (7.798)`** |
| `G5_DensG1_Full` (`G2+G3`, `N=644,947`) | **`0.00%`** | **`21.82%`** | **`0.575782`** | **`0.3670`** | `37.14 /` **`86.65`** | **`0.7903`** | **`0.0165% (0.00665)`** | **`57.18 (7.798)`** |

### 3.2 M3DGR D01 Structure & Reallocation (`a6_qc`, `N = 305,129`, Decoupled Ball `R = 0.25 m`, `9,276` slots)

| Arm (`total_n` conserved) | `k16` `e>0.05m` | `k16` `r>=0.1499m` | Slope (`R=0.25m`) | Pearson $r$ | `Q1` / `Q3` Med Dens (`/m^2`) | `Q3` Act/Opt | `Q3` `e>0.05m` (`med m`) | `E_bound` (`Act/Opt`) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| `G1_Baseline_Current` | `3.16%` | `4.91%` | `1.031833` | `0.4566` | `886.17 / 1726.51` | `0.7480` | `0.357% (0.000800)` | `7.9989 (26.614)` |
| `G2_CurvAdaptiveInitScale` | **`0.00%`** | `2.38%` | `1.031833` | `0.4566` | `886.17 / 1726.51` | `0.7480` | `0.0061% (0.000800)` | `7.9989 (26.614)` |
| `G3_CurvOptimalBudgetRealloc` | `—` | `—` | `1.037783` | `0.4719` | `865.80 / 1680.68` | `0.7434` | `0.310% (0.000792)` | **`7.2676 (23.101)`** |
| `G5_DensG1_Full` (`G2+G3`, `N=305,129`) | **`0.00%`** | **`2.22%`** | `1.037783` | `0.4719` | `865.80 / 1680.68` | `0.7434` | **`0.0059% (0.000792)`** | **`7.2676 (23.101)`** |

*Note*: Across `G1..G5`, decoupled `eval_decoupled_balls` uses ball-neighborhood median `r_max` (`r_q`) for `e_geom` (`3.635%` Oxford `Q3` at `G1` vs per-center `r_max` `8.21%` in `DIAG-G`), ensuring identical geometric definitions before and after point displacements in `G3/G5`.

### 3.3 `G4` Frustum Ghost Filter, Dynamic-Cone Gating & 20k Merge Audit

- **D01 82-camera FoV + dynamic cone filter (`G4`)**:
  - `reject_out_fov_mask`: **`11,607 / 11,607` (`100%`, `3.804%` of D01)** unprojected birth ghosts blocked (`ungated_out_fov_triggers`: `2,579 -> 0`);
  - `admit_static_mask`: `287,178`; `quarantine_mask` (`mean_cred < 0.55`): `6,344`;
  - Clone/split triggers on real checkpoint gradients: total `66,005 -> 57,819`, **`dyn_cone_triggers`: `1,624 -> 0` (`-100%`)**, `out_of_fov`: `2,579 -> 0`, borderline `[0.55, 0.65)` filtered: `3,983`, and high-confidence **`static_fov_triggers` retained: `57,819 / 61,802` (`93.56%`)**.
- **20k Curvature-Aware Merge Audit (`select_curvature_aware_merge_candidates`)** *(note: `select_curvature_aware_merge_candidates` receives unoriented kNN PCA normals in this CPU audit; sign-aligned normal counts are noted alongside for `DENS-G2` orientation parity)*:
  - **Oxford (`20k`)**: `17` accepted groups (`4` flat scale-relaxed > `0.05 m`), `650` curved edge groups protected (`rejected_curved`), `178` `rejected_size` *(sign-aligned normals: `18` accepted [`5` flat scale-relaxed], `613` `rejected_curved`, `214` `rejected_size`)*.
  - **D01 (`20k`)**: `313` accepted groups (`22` flat scale-relaxed), `1,278` `rejected_curved`, `186` `rejected_size` *(sign-aligned normals: `325` accepted [`34` flat scale-relaxed], `1,154` `rejected_curved`, `298` `rejected_size`)*.

---

## 4. Pure-CPU Hook Overhead (`cpu_timing`)

| Online Hook (`utils/dens_adaptive.py`) | Call Cadence in Online 2DGS | `mean` (ms) | `P95` (ms) |
| --- | --- | ---: | ---: |
| `compute_curvature_adaptive_init_scales` (`2,000` new points) | On pointcloud `extend` only | `10.06` | `15.013` |
| `filter_extend_spawn_points` (`2,000` pts × `32` window cams) | On pointcloud `extend` only | `1.93` | `2.06` |
| `select_gated_clone_split_masks` (`305,129` surfels) | Periodic `densify` (every `100–200` iters) | `3.27` | `3.94` |

---

## 5. Next-Step Contract (`DENS-G2` Readiness)

`DENS-G1` clears all Module-G mathematical/variational invariants, frozen anchor/reallocation/gating checks, CPU hook speed checks, and zero-core-growth gates. Wiring `utils/dens_adaptive.py` (paired with Module D masks and Module B budget scheduling) behind explicit `[DENS-G2, experimental]` flags into GPU 2DGS training and measuring true held-out `PSNR / SSIM / LPIPS` and Oxford TLS surface F1 requires a separate Phase 2 GPU step card (`DENS-G2`) with Architect landing note, pre-registration, and user authorization.
