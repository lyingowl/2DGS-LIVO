# Independent Review — REV-DIAG-G

- **Experiment ID**: `DIAG-G` (Step Card `G16`)
- **Reviewer**: AGY Independent Read-Only `research` Subagent (`Role`: `Independent Reviewer DIAG-G`, `conversationId`: `35e80c56-0ef7-4483-a53e-7cad4d7f9944`)
- **Pre-registration**: [diag_g_prereg.md](diag_g_prereg.md)
- **Report Audited**: [diag_g_report.md](diag_g_report.md)
- **Architect Checkpoint**: [diag_g_checkpoint.md](../arch/diag_g_checkpoint.md)
- **Raw Artifacts**: [run_diag_g.py](../../output/graduation/diag_g/run_diag_g.py), [diag_g_results.json](../../output/graduation/diag_g/diag_g_results.json), [diag_g_summary.csv](../../output/graduation/diag_g/diag_g_summary.csv)
- **Verdict**: **`ACCEPT WITH ERRATA`** (all 6 non-blocking errata resolved in `docs/graduation/diag_g_report.md`)

---

## 1. Independent Verification Summary

The read-only `research` subagent (`35e80c56-0ef7-4483-a53e-7cad4d7f9944`) independently verified:

1. **Core-code & repo isolation**: `git status --porcelain` and `git diff` over `train_slam.py`, `scene/__init__.py`, `ros_bridge.py`, `replay_bridge.py`, `scene/gaussian_model.py`, `gaussian_renderer/__init__.py`, and `output/stage_sota/gs_a6/source/repo` are empty (`code_metrics.py` delta = `0`). Pure CPU execution (`map_location="cpu"`, zero `.cuda()`, zero ROS).
2. **Mathematical & script fidelity**:
   - Confirmed 2DGS parameter unpacking (`exp(mp[4])`, `sigmoid(mp[6])`, `grad_accum / denom` on `denom > 0`) matches `GaussianModel.capture()` (`scene/gaussian_model.py:128-134, 267-292, 926`).
   - Confirmed decoupled fixed-radius querying (`50k` centers) cleanly removes $k$-NN $R_k^{-2}$ variance coupling and bit-exact reproduced D01 `R = 0.25 m`, D01 `dynamic_vs_static_cone`, and OXF `R = 0.60 m` slices from raw checkpoints.
   - Confirmed D01 camera intrinsics (`320x240`, `fx = 303.90, fy = 303.92`) and `T_cw = T_lc @ inv(T_wi)` match `pair_live.jsonl` (`max |Δ| = 3.55e-15`) and `semantic_detections.json`.
3. **Denominator closure**:
   - D01 `k = 16` tertiles: `101,710 + 101,709 + 101,710 = 305,129`; OXF terminal tertiles: `214,982 + 214,983 + 214,982 = 644,947`; OXF `iter5000` PLY: `133,903 × 3 = 401,709`.
   - Fixed-radius tertiles close to `49,534` (D01 `R=0.25m`), `46,323` (D01 `R=0.15m`), `49,192` (OXF `R=0.60m`), `46,265` (OXF `R=0.40m`).
   - D01 FOV partition: `201,058 + 92,464 + 11,607 = 305,129`.
4. **All 17 data rows of `diag_g_summary.csv`** and all 106 checked metrics match raw JSON and source CSVs.

## 2. Non-Blocking Errata Resolved After Review

1. `diag_g_summary.csv` line count corrected from `17` to `18 lines` (`1` header + `17` data rows).
2. Direct `v1` coupled $k$-NN D01 Pearson $r = 0.813948$ (`slope = 1.047271`) annotated as measured directly on `terminal_004462.pth` prior to `v2` JSON serialization.
3. Executive summary `e_geom > 0.05 m` fixed-radius values (`8.21%` at `R = 0.60 m`, `31.66%` at `R = 0.40 m`) explicitly qualified as `at Q3` (overall valid-center rates `2.74%` and `14.61%`, vs `27.53%` population $k = 16$).
4. Oxford `prune_log.csv` (`35` rows) disambiguated into `33 densify_and_prune + 2 opacity_reset` (`iter = 4800, 9600`), noting the `iter = 9600` reset confounds terminal `opacity < 0.1` (`30.96%`), while `1,352,663` historical opacity prunes remain a direct churn measure.
5. Scale-saturation bounds labeled accurately as `>= 0.1499 m` / `>= 0.2499 m` (`8.78%`; strict float32 `>= 0.25 m`: `6.72%`).
6. Added preregistered `pos_grad` stratum metrics (`dyn_cone_ge3_hits` median `4.866e-5`, `12.02% >= 2e-4` vs `static_in_boxed_cam_fov_0_box_hits` median `4.955e-5`, `15.30% >= 2e-4`) to Table 4.2.
