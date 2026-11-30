# Architect Landing Note — DENS-G3

- **Task / Experiment ID**: `DENS-G3` (Phase A Follow-Up to `DENS-G2`, mapped to [goal_tree.md](../../research/goal_tree.md) row `G16` / Innovation III / Module G)
- **Date (UTC)**: 2026-11-27
- **Resource Class**: Pure-CPU algorithm/adapter update & offline Oxford/D01 sweep (`0` GPU, completed) -> User-authorized Phase A paired GPU validation (`RTX 3060 Laptop 6 GB` `external_hw_lock`)
- **Pre-registration**: [dens_g3_prereg.md](../graduation/dens_g3_prereg.md)
- **Dossier**: [DENS-G3/meta.md](../../research/experiments/closed/DENS-G3/meta.md)
- **Upstream References**: [dens_g2_report.md](../graduation/dens_g2_report.md) · [dens_g2_checkpoint.md](dens_g2_checkpoint.md) · [dens_g2_review.md](../graduation/dens_g2_review.md)

---

## 1. Problem Statement & Baseline Code-Health Metrics

`DENS-G2` (`e_tol_m=0.02`, `r_max_m=0.20`, `split_require_grad_ratio=0.0`) delivered strong equal-budget 360 s TLS geometry gains on Oxford (`bdg` `acc -29.33%`, `chamfer -10.44%`, `F1@0.10 +0.0276` vs `b3a` at `-3.7%` fewer Gaussians; `g1` `chamfer=0.5745 m`, `F1@0.10=0.5480`), but conceded `-0.261` to `-0.708 dB` `in23` PSNR due to two diagnosed mechanisms:
1. Clamping `r_max_m = 0.20 m` with tight `e_tol_m = 0.02 m` shrank overall Oxford surfel area coverage to **`53.05%`** (`Q1` flat background `78.21%`), under-covering unbounded outdoor sky/foliage regions under a hard `max_gaussians` cap.
2. Ungated curvature/anisotropy splitting (`split_require_grad_ratio = 0.0`) triggered **`332,175`** split candidates on Oxford (`70.7%` with `eff_grad < 0.5 * grad_base`, including `6,383` zero-gradient surfels), consuming `max_gaussians` headroom on low-gradient background splits (`749k–842k` cumulative splits vs `567k` in `b3a`).

Baseline `python3 research/tools/code_metrics.py` entering `DENS-G3`:

```text
train_slam.py                      lines=  7503 flags= 254 longest=[(3072, 'training'), (372, 'training_report')]
ros_bridge.py                      lines=  1325 flags=   0 longest=[(264, '_pc_callback_impl'), (171, '_sync_callback_impl')]
replay_bridge.py                   lines=   967 flags=   0 longest=[(156, '_load'), (118, '_load')]
scene/__init__.py                  lines=  2210 flags=   0 longest=[(412, '_ingest_loop_impl'), (144, '__init__')]
scene/gaussian_model.py            lines=  1515 flags=   0 longest=[(158, '_merge_close_points_impl'), (118, 'extend_xyz')]
gaussian_renderer/__init__.py      lines=   286 flags=   0 longest=[(199, 'render'), (17, '_get_or_realloc_buffer')]
scripts/ {'entries': 386, 'tests': 92, 'runners': 19} utils modules 47
```

---

## 2. Landing Places & Exact Interface Contract

| Component | Target Path & Scope | Budget & Compatibility Contract (`code_health.md`) |
| --- | --- | --- |
| Core algorithm (updated) | [utils/dens_adaptive.py](../../utils/dens_adaptive.py) (`L44-48`, `L212-218`) | Added `split_require_grad_ratio: float = 0.0` to `DensificationConfig` (all existing defaults preserved verbatim -> `scripts/dens_g1_test.py` `7/7` PASS); when `> 0.0`, gates `split_trigger` by `(eff_grad >= split_require_grad_ratio * grad_base)`. Zero `torch`/CUDA/ROS imports; `max_fn_len = 72 <= 150`. |
| CPU SLAM adapter (updated) | [utils/dens_slam_adapter.py](../../utils/dens_slam_adapter.py) (`L57-93`) | Added `DensSlamConfig.from_args(args)` reading `dens_g2_r_max_m` (default `0.20`) and `dens_g2_split_grad_ratio` (default `0.0`) alongside all 6 existing `DENS-G2` flags; validates `r_max_m >= r_min_m > 0` and `split_require_grad_ratio >= 0.0`; `mode='off'` and legacy defaults remain 100% bit-identical. Zero `torch`/CUDA/ROS imports; `max_fn_len = 85 <= 150`. |
| `scene/gaussian_model.py` | **Untouched (`0` lines)** | Existing `DENS-G2` hooks (`set_dens_g2_adapter`, `_dens_g2_init_scales`, `densify_and_prune`, `_apply_merge_normal_filter`) automatically consume `DensSlamConfig.dens_cfg.{r_max_m, e_tol_m, split_require_grad_ratio}` with zero changes. |
| `train_slam.py` (owned by `@sched-b2`) | `_build_dens_g2_adapter` (`L738-756`) & CLI parser (`L7432-7444`) | Replace inline `DensificationConfig(...)` / `DensSlamConfig(...)` construction in `_build_dens_g2_adapter` with `DensSlamConfig.from_args(slam_args)` (net shrinkage inside `_build_dens_g2_adapter`, **`training()` untouched at `3072 <= 3100`**); add 2 default-preserving `[DENS-G3, experimental]` CLI flags (`+4` lines in parser). |
| `cross_dataset/oxford_spires/phase2_dbg/` (owned by `@sched-b2`) | Workcopy builder & arm launcher | Bundle updated `utils/dens_adaptive.py` + `utils/dens_slam_adapter.py`, forward `--dens_g2_r_max_m` & `--dens_g2_split_grad_ratio` in workcopy `train_slam.py`, and add `DENS-G3` arms with locked tuple `(0.035, 0.50, 0.5)`. |
| Unit / parity suite (updated) | [scripts/dens_g2_test.py](../../scripts/dens_g2_test.py) | Added `test_dens_g3_grad_gated_split_and_from_args` verifying `split_require_grad_ratio` suppression of zero/low-grad splits, custom `r_max_m=0.50` flat scale ceiling, `from_args` legacy/OFF parity, and negative-value validation (`8/8` PASS; 4-hook P95 `<= 7.99 ms <= 15.0 ms`). |
| Frozen repos | `output/stage_sota/gs_a6/source/repo`, `output/cross_dataset/oxford_spires/integration/source/repo`, `cross_dataset/oxford_spires/sched_b2/` | **`0` edits** (hard invariant). |

---

## 3. CLI Flag Lifecycle (`[DENS-G3, experimental]`, Legacy-Default Preserving)

Both new flags preserve exact `DENS-G2` / `mode='off'` behavior at their defaults and carry `[DENS-G3, experimental]` in `help=`:
1. `--dens_g2_r_max_m` (`type=float`, `default=0.20`, `[DENS-G3, experimental]` — upper surfel radius clamp in meters for curvature-adaptive init; locked `DENS-G3` value `0.50`)
2. `--dens_g2_split_grad_ratio` (`type=float`, `default=0.0`, `[DENS-G3, experimental]` — minimum `eff_grad / grad_base` ratio required for curvature/anisotropy splits, `0.0` disables; locked `DENS-G3` value `0.5`)

---

## 4. Pinned Pure-CPU Verification

- `CUDA_VISIBLE_DEVICES="" OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 python3 scripts/dens_g2_test.py`: **`8/8` PASS** (`adapter_max=85 <= 150`, `gm_merge=158 <= 169`, `init_2k` P95 `7.99 ms`, `fov_2kx32` P95 `6.92 ms`, `densify_100k` P95 `4.11 ms`, `merge_20k` P95 `5.05 ms` — all `<= 15.0 ms`).
- `CUDA_VISIBLE_DEVICES="" python3 scripts/dens_g1_test.py`: **`7/7` PASS** (`max_fn_len = 72 <= 150`; exact `DENS-G1` invariants preserved).
