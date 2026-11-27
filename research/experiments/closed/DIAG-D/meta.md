# Experiment dossier: DIAG-D

- Goal (research/goal_tree.md row): G15   Step card: Class-agnostic ego-motion compensated optical-flow residual & Mahalanobis test diagnostic (`DIAG-D`)
- Architect: landing note [diag_d_landing.md](../../../../docs/arch/diag_d_landing.md) · close checkpoint [diag_d_checkpoint.md](../../../../docs/arch/diag_d_checkpoint.md) (`ok`, 0 core edits)
- Status: closed
- Opened / closed (UTC): 2026-11-23 / 2026-11-23
- Plan section: `plan.md` `[PHASE1-DIAG]` (`#phase1-diag`)   Snapshot on close: [plan_history_phase1_diag_close_20261123.md](../../../archive/plan_history/plan_history_phase1_diag_close_20261123.md)
- Resource class: CPU   Budget / stop rule: Pure CPU (`CUDA_VISIBLE_DEVICES=""`), `<= 15 min` (extract `3.778 s` + bench `144.25 s`), 0 GPU, 0 ROS master, 0 core code edits

## Roles and actual tools (record substitutions/absences truthfully)

| Role | Tool / model / session id |
|---|---|
| Planner | AGY Planning Turn (user approved 2026-11-23) |
| Architect | AGY Execution ([diag_d_landing.md](../../../../docs/arch/diag_d_landing.md), [diag_d_checkpoint.md](../../../../docs/arch/diag_d_checkpoint.md), `code_metrics.py` delta=0) |
| Coder | AGY Execution (current session `952c198c-1d05-4fdf-a33e-12d6ea120a38`) |
| Reviewer | `REV-DIAG-D`: AGY Independent Read-Only `research` Subagent (`4a309ea0-2948-4890-a80b-3bc61b77465a`) — `ACCEPT WITH ERRATA` |
| Hypothesis agents | N/A (Phase 1 diagnostic) |

## Links

- Prereg: [diag_d_prereg.md](../../../../docs/graduation/diag_d_prereg.md)
- Interface (docs/arch): [diag_d_landing.md](../../../../docs/arch/diag_d_landing.md) · [diag_d_checkpoint.md](../../../../docs/arch/diag_d_checkpoint.md)
- Report: [diag_d_report.md](../../../../docs/graduation/diag_d_report.md)
- Review (+evidence): [diag_d_review.md](../../../../docs/graduation/diag_d_review.md)
- Hypotheses / planner synthesis: [thesis_innovation_and_targets_20261122.md](../../../../dissertation/thesis_innovation_and_targets_20261122.md)
- Raw output (`output/…`): [extract_diag_d_fixtures.py](../../../../output/graduation/diag_d/extract_diag_d_fixtures.py), [extraction_manifest.json](../../../../output/graduation/diag_d/extraction_manifest.json), [run_diag_d.py](../../../../output/graduation/diag_d/run_diag_d.py), [diag_d_results.json](../../../../output/graduation/diag_d/diag_d_results.json), [diag_d_arm_comparison.csv](../../../../output/graduation/diag_d/diag_d_arm_comparison.csv), [diag_d_frame_metrics.csv](../../../../output/graduation/diag_d/diag_d_frame_metrics.csv)
- Manifests / ledgers (`artifacts/…`): N/A

## Facts / interpretation / unknowns

- **Facts (measured, zero semantic detector input, 84 admitted frames)**:
  - `detections.jsonl` schema breakdown: `160` lines = `84` admitted frames (`42 ready` boxed + `42 ready_empty` zero-box) + `76 train_wait` lines; `84/84` matched to `/rgb_img` (`<= 5 us`) with exact `image_md5`.
  - **Dual-branch `/aft_mapped_to_init` sawtooth fix**: timestamp-only `dt > 25 ms` branch selection drops trajectory `d2` median `16.7852 -> 4.7729 mm` (`-71.6%`), improves `Arm3a` `AUROC_global` `0.6429 -> 0.6917` (`sparse_lidar`), and cuts `chi2_95` `fpr_stat42` from `0.3631 -> 0.1251`.
  - **3-arm comparison**: Under `sparse_lidar` (`385,754` px), `AUROC_global / AUROC_within_dyn42`: `Arm1a_RawPhotoL1` `0.6134 / 0.5998` -> `Arm1b_UncompFlowL2` `0.6413 / 0.6542` -> `Arm2_EgoFlowResL2` `0.6915 / 0.7167` -> `Arm3a_MahalanobisChi2_Prior` `0.6917 / 0.7167`; under `dense_voronoi_full` (`6,374,465` px), `Arm3b_DistAware` hits `0.6980 / 0.7344` (`oracle_best_f1_dyn42 = 0.5118`). `Arm2b_WarpPhotoL1` reaches highest `rec@fpr5` (`0.1986` sparse, `f1 = 0.2262 / 0.2595`).
  - **Calibration & outliers**: Normal `dt_prev <= 35 ms` static frames stay near `fpr95 = 0.000–0.024`; stationary YOLO pedestrians (`uid=314, 316, ...`) yield `0.00` recall while moving pedestrians (`uid=128, 133, 137, 146, 246, 255`) yield `60.12%–87.65%` recall at $\chi^2_{2, 0.95} = 5.9915$.
  - **CPU latency**: `primary` (`w=15, it=3`) `P95 = 27.35 ms` (`16` threads) / `25.82 ms` (`1` thread); **`fast_preset` (`w=11, it=2`) `mean = 18.31 ms, P50 = 18.01 ms, P95 = 19.20 ms`** (`<= 20 ms` PASS, `sparse Arm3a AUROC = 0.6811`, `dense Arm3b = 0.6864`).
- **Interpretation**: Zero-semantic ego-flow residual + uncertainty test is CPU-feasible (`P95 = 19.20 ms`) and cleanly outperforms raw frame differencing and uncompensated flow, while directly identifying two Phase 2 requirements: de-sawtooth `/aft_mapped_to_init`, scale $\Sigma_r$ by `dt_prev`/angular pan rate, and fuse `Arm2b` warped photometric residual.
- **Unknown / not measured**: Unseen non-pedestrian dynamic object categories remain `not_measured` until self-collected multi-category dataset; counterfactual online SLAM PSNR impact pending Phase 2 GPU implementation (`CRED-*`).

## Launch ledger (every launch incl. failed / partial; missing log = unknown)

| # | UTC | Command snapshot | Touched CUDA | Outcome |
|---|---|---|---|---|
| 1 | 2026-11-23T12:33Z | `/usr/bin/python3 output/graduation/diag_d/extract_diag_d_fixtures.py` | No | Exit 0 (`3.778 s`), extracted `84/84` exact MD5 pairs + Voronoi/dual-branch metadata |
| 2 | 2026-11-23T12:34Z | `CUDA_VISIBLE_DEVICES="" /home/zcyf/anaconda3/envs/gs_env/bin/python output/graduation/diag_d/run_diag_d.py` | No | Exit 1 (`TypeError`: Python 3.8 `float \| np.ndarray` union syntax) |
| 3 | 2026-11-23T12:37:05Z | `CUDA_VISIBLE_DEVICES="" /home/zcyf/anaconda3/envs/gs_env/bin/python output/graduation/diag_d/run_diag_d.py` | No | Exit 0 (`144.25 s`), wrote `diag_d_results.json` & CSVs; `REV-DIAG-D` `ACCEPT WITH ERRATA` (resolved) |
