# Architect Landing Note — SLAM-QUAL-R1

- **Task / Experiment ID**: `SLAM-QUAL-R1` (Online Rendering Quality, Evaluator Intrinsics Fix, Fast `PoseRefiner` & Full-Image Structural Credibility Weighting; mapped to [goal_tree.md](../../research/goal_tree.md) rows `G5`, `G10`, `G12`, `G14`, `G15`, `G16`)
- **Date (UTC)**: 2026-11-29
- **Pre-registration**: [slam_qual_r1_prereg.md](../graduation/slam_qual_r1_prereg.md)
- **Closed Predecessors**: [slam_pose_fix_landing.md](slam_pose_fix_landing.md) · [slam_pose_fix_checkpoint.md](slam_pose_fix_checkpoint.md) (`DEC-058`)
- **Governance Gate ([code_health.md](../../research/code_health.md))**: Zero new CUDA extensions, zero edits to `ros_bridge.py`, `replay_bridge.py`, `scene/__init__.py`, `gaussian_renderer/__init__.py`, or frozen `output/stage_sota/gs_a6/source/repo`; **`train_slam.py::training()` must remain strictly `<= 3072` lines** (0 net growth inside `training()` by updating existing call sites in-place + extracting helper logic into `utils/slam_health.py`). All 3 new CLI flags carry `[SLAM-QUAL-R1, experimental]` tags and backward-compatible defaults.

---

## 1. Baseline Code-Health Metrics (Post-`DEC-058`, `python3 research/tools/code_metrics.py`)

- `train_slam.py`: `7516` lines, `training() = 3060 <= 3072`, `flags = 271`
- `scene/gaussian_model.py`: `1523` lines (`_merge_close_points_impl = 158`)
- `scene/__init__.py`: `2229` lines (`0` delta in this round)
- `ros_bridge.py`: `1325` (`0` delta) · `replay_bridge.py`: `967` (`0` delta) · `gaussian_renderer/__init__.py`: `286` (`0` delta)
- `utils/`: `51` modules

---

## 2. Diagnostic Motivation (`Step 0` & `Step 0b` Evidence)

1. **`eval_stage2_m3dgr.py` Missing-Intrinsics Evaluation Bug**: `Camera(...)` in `_eval_fixed40_and_forgetting` and `_eval_forgetting_from_bag` omitted `intrinsics={fx,fy,cx,cy,width,height}` (`D02` principal point `cx=164.40, cy=122.77` vs centered `160,120`), shifting every rendered `D02` test frame by `(-4.40 px, -2.77 px)` (`15.9435` vs true `17.0256 dB`, `-1.082 dB` artificial penalty).
2. **`max_radii2D` Screen-Pruning Fix + Online Schedule (`Step 0` Oxford Breakthrough)**: Enabling existing `--screen_prune_pre_densify_radii` + SH3 + normal/dist regularization + relaxing the `0.25 m` clamp (`21.1M` axis hits) lifted `Oxford` test `raw_virtual_rgb` **`20.39 -> 22.28 dB`** (`train 22.58 -> 26.21 dB`) while shrinking Gaussian count **`550,435 -> 154,036 (-72%)`**.
3. **Inconsistent SSIM Weighting & Slow `PoseRefiner` (`Step 0b` & `SLAM-POSE-R1` Errata)**: Unmasked whole-image `1 - ssim` still leaked dynamic walking-pedestrian blur into D02 static space when `CRED-D2` was enabled; `10`-step `PoseRefiner` spent `~66.6 s` on dense Oxford (`PR1-E4`); `eval_oxf_pose_r1.py:_parse_fps` parsed only `iter_per_sec` (`PR1-E1`); and `tls_360s` was skipped (`PR1-E2`).

---

## 3. Approved Changes & Exact Module Boundaries

| File | Exact Scope / Hooks | Budget & Backward Compatibility |
| --- | --- | --- |
| [utils/slam_health.py](../../utils/slam_health.py) | Add `weighted_ssim_loss(pred_chw, gt_chw, weight_1hw, window_size=11)` reusing `utils.loss_utils.create_window` (weighted spatial mean of local SSIM map, zero gradient on zero-weight pixels). | Helper only (`max_fn_len <= 150`). |
| [train_slam.py](../../train_slam.py) | 1. `_sh_degree_step(..., interval=1000)` + pass `interval=int(getattr(slam_args, 'sh_upgrade_interval', 1000))` inside `training()` (`0` net line growth in `training()`).<br>2. In `_compute_weighted_rgb_loss(...)`, when `cred_w is not None` and `--cred_d2_ssim_weight` is enabled, compute `rgb_loss_prod = (1 - opt.lambda_dssim) * Ll1 + opt.lambda_dssim * weighted_ssim_loss(...)`.<br>3. Register 3 CLI flags tagged `[SLAM-QUAL-R1, experimental]`. | `training() <= 3062 <= 3072`; flags default to exact legacy values (`1000`, `False`, `0.1`). |
| [scene/gaussian_model.py](../../scene/gaussian_model.py) | In `extend_xyz` (`L714`), read `getattr(training_args, 'slam_extend_init_opacity', 0.1)` instead of hardcoded `0.1`. | `+2` net lines; default `0.1` unchanged. |
| [scripts/stage2_m3dgr/eval_stage2_m3dgr.py](../../scripts/stage2_m3dgr/eval_stage2_m3dgr.py) | Pass calibrated `intrinsics={fx,fy,cx,cy,width,height}` to `Camera(...)` in `_eval_fixed40_and_forgetting` and `_eval_forgetting_from_bag`. | Offline evaluation bugfix only. |
| [scripts/slam_pose_r1/eval_oxf_pose_r1.py](../../scripts/slam_pose_r1/eval_oxf_pose_r1.py) | `_parse_fps`: fallback `r.get("iter_per_sec") or r.get("fps") or "nan"` (`PR1-E1`). | Evaluation bugfix only. |
| [scripts/slam_pose_r1/build_oxf_pose_workcopy.py](../../scripts/slam_pose_r1/build_oxf_pose_workcopy.py) | Forward the same 3 `[SLAM-QUAL-R1, experimental]` patches into isolated Oxford workcopy `train_slam.py` / `scene/gaussian_model.py`. | Isolated workcopy builder only. |
| `scripts/slam_qual_r1/run_slam_qual_r1.py` | Paired 4-arm runner (`d02_qual_b0`, `d02_qual_bdg_pose`, `oxf_qual_b0`, `oxf_qual_bdg_pose`) outputting to `output/graduation/slam_qual_r1/`, passing `--run-tls` on Oxford. | Pure experiment runner. |

---

## 4. New CLI Flag Lifecycle (`3` Flags, Backward-Compatible Defaults)

| Flag | Type | Default | `[SLAM-QUAL-R1, experimental]` Meaning |
| --- | --- | --- | --- |
| `--sh_upgrade_interval` | `int` | `1000` | Iterations between `oneupSHdegree()` calls (`1000` preserves legacy schedule). |
| `--cred_d2_ssim_weight` | `store_true` | `False` | Weight the SSIM structural loss term consistently with active credibility/static weights. |
| `--slam_extend_init_opacity` | `float` | `0.1` | Initial linear opacity for points added via `extend_xyz` (`0.1` preserves legacy init). |
