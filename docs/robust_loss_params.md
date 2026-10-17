# Robust RGB Loss Parameters (train_slam.py)

This document summarizes the `--robust_rgb_loss` related modes and parameters
implemented in `train_slam.py` as of the 2026-07-26 code snapshot.

Modes
- `quantile` (default when `--robust_rgb_loss_mode=quantile`): Per-frame fixed
  quantile threshold. Controlled by `--robust_loss_quantile` (default `0.8`).
  Mask keeps pixels with residual <= per-frame quantile.
- `robustnerf` (Sabour et al. CVPR2023 implementation): Uses
  `--robustnerf_inlier_quantile` (default `0.5`) as the inlier criteria,
  then applies a box-filter (`--robustnerf_box_size`) and an inlier diffusion
  neighborhood (`--robustnerf_neighborhood`, `--robustnerf_neighborhood_tr`) to
  promote pixels back to inlier status.

Key notes
- `--robust_loss_quantile` is only used in `quantile` mode; in
  `robustnerf` mode the inlier quantile is `--robustnerf_inlier_quantile`.
- Training PSNR is computed on `static_pixel_mask` (which defaults to all-ones
  unless `--exclude_dynamic_from_rgb_loss` is used). Therefore `Ll1` (the
  masked L1 used for optimization) and reported PSNR may diverge; use the
  partitioned eval (`eval_log.csv`) to inspect `low/high` residual PSNR.

Recommended ablation (per plan):
1. Baseline (no robust loss)
2. `--robust_rgb_loss --robust_rgb_loss_mode robustnerf` (default inlier=0.5)
3. `--robust_rgb_loss --robust_rgb_loss_mode quantile --robust_loss_quantile 0.8`

When comparing, use the same fixed per-frame partitioning (baseline residual)
to split pixels into `low`/`high` for fair PSNR comparison.
