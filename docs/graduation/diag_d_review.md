# Independent Review — REV-DIAG-D

- **Experiment ID**: `DIAG-D` (Step Card `G15`)
- **Reviewer**: AGY Independent Read-Only `research` Subagent (`Role`: `Independent Reviewer DIAG-D`, `conversationId`: `4a309ea0-2948-4890-a80b-3bc61b77465a`)
- **Pre-registration**: [diag_d_prereg.md](diag_d_prereg.md)
- **Report Audited**: [diag_d_report.md](diag_d_report.md)
- **Architect Checkpoint**: [diag_d_checkpoint.md](../arch/diag_d_checkpoint.md)
- **Raw Artifacts**: [extract_diag_d_fixtures.py](../../output/graduation/diag_d/extract_diag_d_fixtures.py), [extraction_manifest.json](../../output/graduation/diag_d/extraction_manifest.json), [run_diag_d.py](../../output/graduation/diag_d/run_diag_d.py), [diag_d_results.json](../../output/graduation/diag_d/diag_d_results.json), [diag_d_arm_comparison.csv](../../output/graduation/diag_d/diag_d_arm_comparison.csv), [diag_d_frame_metrics.csv](../../output/graduation/diag_d/diag_d_frame_metrics.csv)
- **Verdict**: **`ACCEPT WITH ERRATA`** (all 3 non-blocking doc errata and 1 traceability note resolved in `diag_d_prereg.md` & `diag_d_report.md`)

---

## 1. Independent Verification Summary

The read-only `research` subagent (`4a309ea0-2948-4890-a80b-3bc61b77465a`) independently verified:

1. **Core-code & repo isolation**: `git status --porcelain` and `git diff` over `train_slam.py`, `ros_bridge.py`, `replay_bridge.py`, `scene/`, `gaussian_renderer/`, and `utils/` are empty; `code_metrics.py` matches baseline (`0` delta); `output/stage_sota/gs_a6/source/repo` has zero changes after `2026-11-22`.
2. **Coordinate math & fixture provenance (`extract_diag_d_fixtures.py`)**:
   - Confirmed `quat_to_rot_ros` and `w2c = T_cl @ T_li @ inv(T_wi)` match `ros_bridge.py:481-497` (`imu_fastlivo`) and `calibration.json` (`0.0` `scaled_K` diff, `w2c` orthogonality max error `8.77015e-7`).
   - Confirmed `detections.jsonl` schema (`160` lines = `42 ready + 42 ready_empty + 76 train_wait`), `84/84` `/rgb_img` matches within `234 ns` + exact MD5 matches, and timestamp-only (`dt > 25 ms`, zero semantics) de-sawtoothing of `/aft_mapped_to_init` (`2,891 -> 1,446` msgs, `d2`: `16.7852 -> 4.7729 mm`).
3. **Algorithmic isolation & analytic verification (`run_diag_d.py`)**:
   - Confirmed zero semantic box leakage: `box_masks` / `box_counts` never enter Farneback optical flow, Voronoi depth fill, ego-flow projection, $J_d = \partial \mathbf f_s/\partial D$, or Mahalanobis $D^2$; quantile thresholds (`FPR=5%/1%`) calibrate strictly on the `42` zero-box static frames.
   - Numerically verified analytic $J_d$ vs central finite differences (`idx=34`, max `float32` diff `7.21e-5`), closed-form $2\times 2$ Mahalanobis $D^2$ vs `r.T @ inv(Sigma) @ r` (`max diff = 9.02e-6`), Voronoi nearest-pixel labels (`0` mismatches), and tie-aware AUROC (`0.0` diff).
4. **Denominator closure & per-frame spot checks**:
   - `sparse_lidar`: `175,665 + 171,157 + 38,932 = 385,754` (matches `extraction_manifest.json` total `385,754` with `0` frame discrepancy); `dense_voronoi_full`: `3,175,058 + 2,444,608 + 754,799 = 6,374,465`.
   - Spot-checked `eval_idx = 7` (static pan outlier), `33, 34, 35, 37, 63, 65` (moving pedestrians), and `80` (stationary pedestrian) directly from `d02_eval_pairs.npz` vs `diag_d_frame_metrics.csv` (`< 1e-4` exact).

## 2. Non-Blocking Errata Resolved After Review

1. Updated residual `118` frame count in `docs/graduation/diag_d_prereg.md:24` to `42` (`ready_empty`) matching the §2 schema amendment.
2. Disambiguated `eval_idx=7` (`uid=29`, `med_fo_bg_sp = 1.8348 px`, `med|fs| = 5.083 px`, `fpr95 = 0.9226`) from the other 12 static `dt >= 60 ms` pan spikes (`|fo| = 3.87–7.34 px`) in `diag_d_report.md` §4.3.
3. Clarified in `diag_d_report.md` §1 that `uid=128` (`85.08%` bg FPR, `drot = 1.37 deg`) is a high-pan outlier, whereas `dt >= 80 ms` frames `uid=137, 146, 255` maintain `3.84%–4.89%` bg FPR.
4. Attributed `raw_dual_branch_odom_sparse` `AUROC_within_dyn42 = 0.6826` explicitly to `Arm2_EgoFlowResL2` (`diag_d_results.json:1413`) with verified match (`0.6826`) for `Arm3a`.
