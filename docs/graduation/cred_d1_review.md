# Independent Review — REV-CRED-D1

- **Experiment ID**: `CRED-D1` (Phase 2 Round 2, mapped to [goal_tree.md](../../research/goal_tree.md) row `G15`, Innovation I / Module D)
- **Reviewer**: AGY Independent Read-Only `research` Subagent (`Role`: `Independent Reviewer CRED-D1`, `conversationId`: `0b046073-3858-44d3-8254-8ebb1d137a3b`, `2026-11-24 UTC`)
- **Pre-registration**: [cred_d1_prereg.md](cred_d1_prereg.md)
- **Report Audited**: [cred_d1_report.md](cred_d1_report.md)
- **Architect Landing / Checkpoint**: [cred_d1_landing.md](../arch/cred_d1_landing.md) | [cred_d1_checkpoint.md](../arch/cred_d1_checkpoint.md)
- **Implementation & Artifacts**: [utils/cred_dynamic.py](../../utils/cred_dynamic.py), [scripts/cred_d1_test.py](../../scripts/cred_d1_test.py), [run_cred_d1_bench.py](../../output/graduation/cred_d1/run_cred_d1_bench.py), [cred_d1_results.json](../../output/graduation/cred_d1/cred_d1_results.json), [cred_d1_arm_comparison.csv](../../output/graduation/cred_d1/cred_d1_arm_comparison.csv), [cred_d1_frame_metrics.csv](../../output/graduation/cred_d1/cred_d1_frame_metrics.csv)
- **Verdict**: **`ACCEPT WITH ERRATA`** (0 blocking scientific, isolation, or code-health defects; all 3 non-blocking errata / `CRED-D2` readiness notes resolved across `cred_d1_prereg.md`, `cred_d1_report.md`, and `cred_d1_checkpoint.md`)

---

## 1. Independent Verification Summary

1. **Core-code isolation & code health**:
   - `git status --short` over `train_slam.py`, `ros_bridge.py`, `replay_bridge.py`, `scene/`, `gaussian_renderer/`, and `output/stage_sota/gs_a6/source/repo` empty; `python3 -B research/tools/code_metrics.py` matches `cred_d1_checkpoint.md` exactly (`train_slam.py lines=7339 flags=241`, `utils modules 42`, `scripts/ entries 381`, `<id>_*` script naming `scripts/cred_d1_test.py`).
   - AST check on `utils/cred_dynamic.py`: strictly CPU imports only (`0` `torch`/CUDA/ROS imports); max function length **`105` lines** (`process_frame`, L472–576), all `<= 150`.
   - `0` broken links inside `cred_d1_prereg.md`, `cred_d1_landing.md`, `cred_d1_report.md`, and `cred_d1_checkpoint.md`.
2. **Unit suite & mathematical verification**:
   - Read-only execution of `scripts/cred_d1_test.py`: exit `0`, **`6/6` PASS** (`fd_err = 5.94e-05`, 50k Gaussian MC `fpr95 = 0.0493`, §4.2 bound `0.00072 <= 0.15879`).
   - Verified `_se3_inv` across all 168 D02 `w2c` matrices (`max diff vs inv = 4.711e-06`), `densify_depth_voronoi` bit-for-bit parity vs `run_diag_d.py` (`0` diffs across all 84 frames), `float32` vs `float64` ego-flow parity (`6.390e-05`), exact $2\times 2$ quadratic form `compute_mahalanobis_d2` (`max diff = 5.704e-07`), and out-of-FoV `cv2.remap` exact `0.0` reset.
3. **Zero-semantic isolation, `C1` anchor & latency**:
   - Confirmed `0` occurrences of `box_mask`, `box_count`, or `yolo` inside `utils/cred_dynamic.py` and `run_single_arm(...)`.
   - Independent in-memory re-run of `C1..C5` reproduced `cred_d1_results.json` to **`4.715e-13`** (`C1` anchor vs `diag_d_results.json`: `6.92e-06` sparse AUROC diff, `1.71e-05` `fpr_stat42` diff).
   - Independent single-thread `OMP=1 OPENBLAS=1 cv2=1` `C5_FastPreset_TemporalCred` benchmark measured **`mean = 13.72 ms, P50 = 13.77 ms, P95 = 15.16 ms, max = 15.88 ms`** (confirming `14.01 ms / 15.44 ms P95 <= 20.0 ms`).

---

## 2. Non-Blocking Errata Resolved

1. **Time-gap exponent `temporal_tau_ms = 1500.0 ms` (`cred_d1_prereg.md:39` vs `utils/cred_dynamic.py:52,433-440`)**: Documented exact causal scaling `decay = 0.65 ** max(1.0, dt_kf_ms / 1500.0)` (`[0.345, 0.650]` across `1.462–3.701 s` D02 gaps) in `cred_d1_prereg.md` §3 and `cred_d1_report.md` §1.
2. **Tolerance, timing-note & boundary-pixel disclosures (`cred_d1_report.md`)**: Clarified `<= 1e-4` prereg vs `< 2e-4` runtime assert (actual drift `<= 1.71e-5`), removed unlogged `22.95 ms` inline baseline phrase from `cred_d1_report.md` §4, attributed `+1` dense pixel (`754,800` vs `754,799`) strictly to `float32` vs `float64` ego-flow FoV boundary rounding, reported full-precision `-36.44%` / `-36.29%` FPR drops, and updated `uid=246` group label to `dt >= 70 ms` (`70.759 ms`).
3. **`CRED-D2` readiness checklist (`cred_d1_checkpoint.md` §4)**: Logged locking `_prev_w2c` / `_cache` inside `DynamicCredibilityEstimator.process_frame` (or single-thread confinement) and adding dedicated unit tests for `apply_optional_semantic_prior` + non-identity temporal warp prior prior to GPU wiring.
