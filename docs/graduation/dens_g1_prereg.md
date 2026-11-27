# DENS-G1 — Approved Pure-CPU Pre-registration

- **Experiment ID**: `DENS-G1` (Phase 2 Round 3, mapped to [goal_tree.md](../../research/goal_tree.md) row `G16`, Module G / Innovation III)
- **Architect Landing**: [dens_g1_landing.md](../arch/dens_g1_landing.md)
- **Date (UTC)**: 2026-11-24
- **Resource & Isolation Contract**: Standalone module `utils/dens_adaptive.py` (`<= 150` lines/fn, `0` `torch`/CUDA/ROS imports) + pure-CPU unit suite `scripts/dens_g1_test.py` + pure-CPU 5-arm benchmark on frozen Oxford & D01 checkpoints (`<= 15 min`, `CUDA_VISIBLE_DEVICES=""`, **0 GPU, 0 ROS master, 0 core SLAM code changes**).
- **Provenance note**: Pure-CPU prototype code `utils/dens_adaptive.py` and `scripts/dens_g1_test.py` were drafted while awaiting independent review completion of `REV-CRED-D1`; `G4` far-depth bound (`max_spawn_depth_m = 15.0 m`) in `run_dens_g1_bench.py` was aligned to `diag_g_report.md` (`11,607` ghosts) before final benchmark execution.

---

## 1. Research Questions (Grounded in `DIAG-G`)

1. **Mathematical & variational invariants**: Does `utils/dens_adaptive.py` satisfy (i) curvature-bounded scale error $e_{\mathrm{geom}} = \frac{1}{2}\hat\kappa r_{\text{init}}^2 \le e_{\mathrm{tol}}$ wherever unclamped by `r_min`, (ii) exact log-log slope `2/3` and Hölder geometric error bound reduction $E(n^*) < E(n_{\text{unif}})$ under fixed total budget, and (iii) credibility/FoV-gated clone/split, voxel-keyed delayed fusion quarantine, flat-only merge scale relaxation, and E1 occlusion-release tracking?
2. **Curvature-bounded scaling & fixed-budget optimal reallocation (Oxford `N=644,947` & D01 `N=305,129`)**: Using `DIAG-G`'s exact `50,000` fixed-radius physical query balls (`seed=42`, `R=0.60 m` Oxford, `R=0.25 m` D01), to what extent does curvature-adaptive scaling (`G2`) eliminate extreme tangent error (`27.53% k=16 > 0.05 m`) and scale saturation (`61.79% >= 0.1499 m`), and how far does strict equal-`N` reallocation (`G3`/`G5`, compressing flat `Q1` pairs and reallocating slots to curved `Q3` regions) move Oxford's `0.304215` slope toward `2/3` and cut `E_bound`?
3. **Frustum extend filtering & dynamic-cone densification gating (D01 `82` cameras)**: Under `DIAG-G`'s exact `15.0 m` frustum bound, does `filter_extend_spawn_points` eliminate `100%` of the `11,607` unprojected out-of-FOV birth ghosts and block spurious `clone`/`split` triggers inside dynamic cones (`mean_cred < 0.55`) while keeping CPU hook cost minor (`<= 15 ms`)?

---

## 2. Frozen Inputs (Read-Only)

- **Oxford-Spires (`OXF-FULL-B1-R4`)**: `terminal_009657.pth` (`N = 644,947`), evaluated on `50,000` fixed-radius `R = 0.60 m` balls (`49,192` baseline valid centers).
- **M3DGR D01 (`a6_qc`)**: `terminal_004462.pth` (`N = 305,129`), `pair_live.jsonl` (`82` accepted train cameras), and `semantic_detections.json`, evaluated on `50,000` fixed-radius `R = 0.25 m` balls (`49,534` baseline valid centers).

---

## 3. Method Formulation (`utils/dens_adaptive.py`)

- **Curvature-bounded scale init**:
  $$r_{\text{curv}} = \sqrt{\frac{2 e_{\mathrm{tol}}}{\max(\hat\kappa, \kappa_{\min})}}, \qquad r_{\text{init}} = \mathrm{clip}(\min(s_{\text{knn}}, r_{\text{curv}}),\, r_{\min},\, r_{\max})$$
  with defaults $e_{\mathrm{tol}}=0.02\text{ m}$, $r_{\min}=0.005\text{ m}$, $r_{\max}=0.20\text{ m}$, $\kappa_{\min}=0.05\text{ m}^{-1}$.
- **Hölder variational target & equal-`N` reallocation**:
  $$n^*(x) \propto [W(x)\,\max(\hat\kappa(x), \kappa_{\text{floor}})^2]^{1/3}, \qquad E_{\text{bound}}(n) = \sum_i \frac{W_i \kappa_i^2}{n_i^2}$$
  Fixed-budget offline audit (`realloc_frac = 0.16` Oxford, `0.08` D01) merges over-allocated flat normal-aligned pairs ($\cos \ge 0.90$) and reinvests those exact `n_slots` into tangent-plane splits at highest $\hat\kappa / (n/n^*)$, guaranteeing `total_n == N_orig`.
- **Methodology note on decoupled `e_geom` across shifted clouds**: Because `G3/G5` physically move/add points around fixed 3D query centers, `eval_decoupled_balls` computes ball-level `r_q` uniformly as median `r_max` of surfels inside each ball across `G1..G5` (`k=16` metrics evaluate exact per-surfel `r_max`).
- **Credibility & FoV gating + delayed fusion**: Blocks clone/split unless `visible_views >= 1` and `static_cred >= 0.65`, boosts effective gradient up to `2.5x` when $e_{\mathrm{geom}} > e_{\mathrm{tol}}$, rejects extend spawns outside camera FoV, and quarantines uncertain points in `DelayedFusionBuffer` until `confirm_hits >= 2`.

---

## 4. 5 Ablation Arms

1. **`G1_Baseline_Current`**: Frozen checkpoint baseline anchor (`DIAG-G`).
2. **`G2_CurvAdaptiveInitScale`**: Curvature-bounded `r_init` applied (`e_tol = 0.02 m`, `[0.005, 0.20]`).
3. **`G3_CurvOptimalBudgetRealloc`**: Strict equal-`N` flat-merge / curved-split reallocation on original coordinates/scales.
4. **`G4_StaticCredGated_FrustumFilter`**: D01 82-camera FoV spawn filter (`15.0 m` far bound matching `DIAG-G`) + credibility-gated clone/split over `dyn_cone` vs `static_fov`, plus 20k flat-vs-curved merge audit.
5. **`G5_DensG1_Full`**: Combined `G2 + G3 + G4` + CPU timing microbenchmarks (`init_scales_2k`, `gated_clone_split_305k`, `fov_filter_2k_x_32cams`).

---

## 5. Stop Rules, Budget & Epistemic Boundary

- **Stop rules**: Abort if (i) `G1` fails `DIAG-G` anchors (`Oxford R=0.60m slope 0.304215`, `k16 e>0.05m 0.275322` within `<= 2e-4`, or `D01` `11,607` out-of-FOV ghosts), (ii) `G3`/`G5` violates `total_n == N_orig`, (iii) any function in `utils/dens_adaptive.py` exceeds `150` lines or imports `torch`/CUDA/ROS, or (iv) any core SLAM file changes.
- **CPU budget**: `<= 15 min` total wall clock (`0 GPU`).
- **Epistemic boundary**: `DENS-G1` measures standalone geometric bounds, fixed-`N` reallocation geometry, ghost filtering, and CPU timing on frozen checkpoints; real 2DGS online optimization PSNR/SSIM/LPIPS and TLS surface accuracy/F1 remain **`not_measured`** until Phase 2 GPU integration `DENS-G2`.
