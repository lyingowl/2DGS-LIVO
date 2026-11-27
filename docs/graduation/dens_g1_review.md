# Independent Review — REV-DENS-G1

- **Experiment ID**: `DENS-G1` (Phase 2 Round 3, mapped to [goal_tree.md](../../research/goal_tree.md) row `G16`, Innovation III / Module G)
- **Reviewer**: AGY Independent Read-Only `research` Subagent (`Role`: `Independent Reviewer DENS-G1`, `conversationId`: `54068810-5696-4c64-9bbf-7895163dfb4b`, `2026-11-24 UTC`)
- **Pre-registration**: [dens_g1_prereg.md](dens_g1_prereg.md)
- **Report Audited**: [dens_g1_report.md](dens_g1_report.md)
- **Architect Landing / Checkpoint**: [dens_g1_landing.md](../arch/dens_g1_landing.md) | [dens_g1_checkpoint.md](../arch/dens_g1_checkpoint.md)
- **Implementation & Artifacts**: [utils/dens_adaptive.py](../../utils/dens_adaptive.py), [scripts/dens_g1_test.py](../../scripts/dens_g1_test.py), [run_dens_g1_bench.py](../../output/graduation/dens_g1/run_dens_g1_bench.py), [dens_g1_results.json](../../output/graduation/dens_g1/dens_g1_results.json), [oxf_dens_ablation.csv](../../output/graduation/dens_g1/oxf_dens_ablation.csv), [d01_dens_ablation.csv](../../output/graduation/dens_g1/d01_dens_ablation.csv)
- **Verdict**: **`ACCEPT WITH ERRATA`** (0 blocking scientific, isolation, or code-health defects; all 4 non-blocking errata / `DENS-G2` hardening items resolved across `dens_g1_report.md` and `dens_g1_checkpoint.md`)

---

## 1. Independent Verification Summary

1. **Core-code isolation & code health**:
   - `git status --short` and `git diff --name-only` over `train_slam.py`, `ros_bridge.py`, `replay_bridge.py`, `scene/`, `gaussian_renderer/`, and `output/stage_sota/gs_a6/source/repo` both returned empty (`rc = 0`); `code_metrics.py` matches `dens_g1_checkpoint.md` identically (`train_slam.py lines=7339 flags=241`, `utils modules 43`, `scripts/ entries 382`, `<id>_*` naming `scripts/dens_g1_test.py`).
   - AST audit on `utils/dens_adaptive.py` (`447` lines): strictly pure-CPU imports (`__future__, dataclasses, math, numpy, scipy.spatial, threading, typing`; `0` `torch`/CUDA/ROS); longest function **`61` lines** (`estimate_local_geometry_knn`, L49–109), all `<= 150`.
   - Zero broken links inside `dens_g1_prereg.md`, `dens_g1_landing.md`, `dens_g1_report.md`, and `dens_g1_checkpoint.md`.
2. **Unit suite & mathematical audit (`scripts/dens_g1_test.py`)**:
   - Independently executed under `CUDA_VISIBLE_DEVICES=""`: exit `0`, **`6/6` PASS** (`r_plane=0.1500, r_cyl=0.0730`; `slope=0.666667`, `E_opt/E_unif=0.6239`).
   - Verified `estimate_local_geometry_knn` parity vs `run_diag_g.py`, $e_{\mathrm{geom}} \le e_{\mathrm{tol}}$ scale clipping, variational KKT $n^* \propto (W\kappa^2)^{1/3}$, mutually exclusive gated `clone`/`split` masks, `RLock` guards in `DelayedFusionBuffer` and `OcclusionReleaseTracker`, and flat-merge rules.
3. **`DIAG-G` anchors, equal-`N` conservation & CSV/JSON parity**:
   - `0.0` float diff vs `output/graduation/diag_g/diag_g_results.json`: Oxford `R=0.60 m` `slope = 0.3042145094288606`, `valid_centers = 49,192`, `k=16 e_geom > 0.05m = 0.27532184815186367`; D01 `R=0.25 m` `slope = 1.031833482530218`, `11,607` out-of-FOV surfels under `15.0 m` bound.
   - Verified strict conservation (`644,947` Oxford, `62,031` slots = `9.62%`; `305,129` D01, `9,276` slots = `3.04%`) and exact `G4` denominator closure (`11,607 + 287,178 + 6,344 = 305,129`).

---

## 2. Non-Blocking Errata Resolved

1. **Unoriented PCA normals in 20k merge audit (`run_dens_g1_bench.py:320`, `utils/dens_adaptive.py:94-96, 372-378`, `dens_g1_report.md` §3.3)**: Disclosed that `eigh` eigenvectors carry arbitrary `±n` signs so sign-aligning group normals shifts D01 20k from `313 (22) / 1,278 / 186` to `325 (34) / 1,154 / 298` and Oxford 20k from `17 (4) / 650 / 178` to `18 (5) / 613 / 214`; `DENS-G2` must feed oriented surfel normals.
2. **Borderline `3,983` triggers (`0.55 <= mean_cred < 0.65`) in `G4` (`dens_g1_report.md` §1 & §3.3)**: Clarified exact `66,005 = 2,579 out_fov + 1,624 dyn_cone (<0.55) + 3,983 borderline [0.55, 0.65) + 57,819 admitted (>=0.65)` breakdown (`93.56%` of `61,802` static-FoV triggers retained).
3. **Precision, header & latency clarifications (`dens_g1_report.md` §1, §3.1, §3.2, §4)**: Reported exact float Oxford `E_bound` drop `-12.0944%` (`-12.09%`), renamed table column header `k16 r>=0.15m` -> `k16 r>=0.1499m`, and clarified `init_scales_2k` `mean = 10.06 ms, P95 = 15.013 ms`.
4. **Pre-`DENS-G2` edge-case & concurrency hardening (`dens_g1_checkpoint.md` §4)**: Logged `n == 1` guard in `estimate_local_geometry_knn`, per-step deduplication + inside-lock `size()` in `DelayedFusionBuffer.step`, and warp/surfel-ID indexing in `OcclusionReleaseTracker` prior to `DENS-G2`.
