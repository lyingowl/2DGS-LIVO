# Architect Landing Note — DENS-G2

- **Task / Experiment ID**: `DENS-G2` (Phase 2 GPU Integration Round 3, mapped to [goal_tree.md](../../research/goal_tree.md) row `G16` / Innovation III / Module G)
- **Date (UTC)**: 2026-11-26
- **Resource Class**: Pure-CPU adapter & parity gate (`scripts/dens_g2_test.py`, `0` GPU) -> User-authorized paired GPU Stage 1/2 (`RTX 3060 Laptop 6 GB` emulated profile)
- **Pre-registration**: [dens_g2_prereg.md](../graduation/dens_g2_prereg.md)
- **Dossier**: [DENS-G2/meta.md](../../research/experiments/closed/DENS-G2/meta.md)
- **Governance Gate (`protocol.md` §2a)**: **Awaiting explicit user approval** before any edit to core SLAM files (`scene/gaussian_model.py`, `train_slam.py`, `scene/__init__.py`) or CUDA launch (`0` core edits / `0` GPU executed at landing note authoring).

---

## 1. Baseline Code-Health Metrics (`python3 research/tools/code_metrics.py`)

Canonical pre-Phase-2-GPU baseline (from [dens_g1_checkpoint.md](dens_g1_checkpoint.md)):

```text
train_slam.py                      lines=  7339 flags= 241 longest=[(3109, 'training'), (372, 'training_report')]
ros_bridge.py                      lines=  1319 flags=   0 longest=[(264, '_pc_callback_impl'), (168, '_sync_callback_impl')]
replay_bridge.py                   lines=   967 flags=   0 longest=[(156, '_load'), (118, '_load')]
scene/__init__.py                  lines=  2201 flags=   0 longest=[(404, '_ingest_loop_impl'), (143, '__init__')]
scene/gaussian_model.py            lines=  1285 flags=   0 longest=[(169, '_merge_close_points_impl'), (102, 'extend_xyz')]
gaussian_renderer/__init__.py      lines=   286 flags=   0 longest=[(199, 'render'), (17, '_get_or_realloc_buffer')]
scripts/ {'entries': 382, 'tests': 92, 'runners': 19} utils modules 43
```

Pre-GPU preparation invariants verified:
- Core SLAM files (`scene/gaussian_model.py`, `scene/__init__.py`, `ros_bridge.py`, `replay_bridge.py`, `gaussian_renderer/__init__.py`, `train_slam.py`) and frozen `output/stage_sota/gs_a6/source/repo`: **`0` edits made by `DENS-G2` preparation**.
- New adapter [utils/dens_slam_adapter.py](../../utils/dens_slam_adapter.py): pure CPU NumPy/SciPy (optional CPU-only tensor duck-typing, `0` CUDA/ROS hard dependencies), AST max function length = **`85` lines (`<= 150`)**.
- New test suite [scripts/dens_g2_test.py](../../scripts/dens_g2_test.py): strictly named `<id>_*` per [code_health.md](../../research/code_health.md).

---

## 2. Planned Landing Places & Exact Hook Ranges (Pre-Approval Blueprint)

All hooks stay completely dormant (`mode='off'` exact passthrough) unless explicitly enabled via `[DENS-G2, experimental]` CLI flags after user authorization.

| Component | Exact Target & Line Range | Planned Hook & Budget Contract (`code_health.md`) |
| --- | --- | --- |
| CPU Adapter (implemented) | [utils/dens_slam_adapter.py](../../utils/dens_slam_adapter.py) | Wraps hardened [utils/dens_adaptive.py](../../utils/dens_adaptive.py); provides `quaternions_to_oriented_normals`, `PersistentIdTracker`, `spatial_voxel_ids`, `enforce_densify_budget_cap`, `DensificationSlamAdapter` (`adapt_extend_init_scales`, `filter_extend_candidates`, `adapt_densify_masks`, `adapt_merge_candidates`, `track_occlusion_release`); all functions `<= 150` lines (`max = 85`). |
| `GaussianModel` state & setup | `scene/gaussian_model.py` (`L137-184`, `L571-592`) | Attach optional `self._dens_g2_adapter = None`, persistent monotonic `self._surfel_ids` (`int64` tensor, `None` when `off`), and per-surfel cross-view visibility counter `self._visible_views` (`int32` tensor, `None` when `off`). |
| `GaussianModel.extend_xyz` | `scene/gaussian_model.py` (`L468-570`; scale init `L478-497`, append `L522-569`) | When `self._dens_g2_adapter` is active (`mode != 'off'`), call `adapt_extend_init_scales(pcd.points, knn_scales=sqrt(dist2))` to replace unconstrained `log(sqrt(dist2))` with curvature-bounded `log_scales_2d` (keeping $0.5 \hat{\kappa} r^2 \le e_{\text{tol}}$), allocate monotonic IDs via `PersistentIdTracker.on_extend(n_new)`, and append zeroed `_visible_views`. |
| `GaussianModel` lifecycle alignment | `scene/gaussian_model.py` (`L762-785` `prune_points`, `L810-863` `densification_postfix`, `L989-998` `add_densification_stats`) | Slice `_surfel_ids` and `_visible_views` identically to `merge_grad_accum` (`[T-M2]` lockstep invariant); increment `_visible_views[update_filter] += 1` inside `add_densification_stats`; assign fresh IDs to cloned/split children. |
| `GaussianModel.densify_and_prune` | `scene/gaussian_model.py` (`L876-987`; `densify_and_split` `L876-903`, `densify_and_clone` `L906-922`, `densify_and_prune` `L925-987`) | When active, compute gated `(clone_mask, split_mask)` via `adapt_densify_masks(...)` (static credibility + cross-view FoV visibility + curvature error + anisotropy + fixed-`N` / `max_gaussians` budget cap) and feed masked selection to clone/split; keep `mode='off'` path 100% unchanged. |
| `GaussianModel._merge_close_points_impl` | `scene/gaussian_model.py` (`L430-432` `_rotation_to_normals`, `L1036-1204`; group gating `L1067-1156`) | Extract oriented surfel normals from `self._rotation` (`build_rotation[:, :, 2]`) and delegate curvature-aware flat-relaxation / curved-edge protection to `adapt_merge_candidates(..., align_normal_signs=False)` when active. |
| `train_slam.py` `training()` hook | `train_slam.py` (`L5578-5623`, specifically `L5606-5622`) | Extract the 17-line inline `densify_and_prune` + `_write_prune_log_row` + `_run_scheduled_gaussian_merge` call block into a 1-line module-level helper `_run_densify_and_merge_step(...)` outside `training()`. **Net change inside `training()` is `<= 0` lines (`<= 3109`, no `training()` growth waiver needed).** |
| `train_slam.py` merge helper | `train_slam.py` (`L657-706` `_run_scheduled_gaussian_merge`) | Pass optional `dens_g2_adapter` / `camera_provider` visibility context to scheduled merge when `--dens_g2_mode != off`. |
| `train_slam.py` CLI flags | `train_slam.py` (`L7260-7267` parser section) | Add 6 `[DENS-G2, experimental]` default-OFF flags (`<= +20` net lines across parser definitions, bounded waiver requested at user approval; `training()` net `<= 0`). |
| `scene/__init__.py` spawn hook (Stage 2 optional) | `scene/__init__.py` (`L1800-1830` lock-free extend, `L1932-1958` `_extend`) | **Untouched (`0` lines) in Stage 1 (`OXF`)**. For Stage 2 dynamic spawn filtering (`D01`), either inject a pre-extend filter callback from `train_slam.py` (`filter_extend_candidates` + `DelayedFusionBuffer`) or invoke a 1-line callback in `_extend` behind explicit user approval. |
| Frozen reference | `output/stage_sota/gs_a6/source/repo` | Untouched (`0` changes per TB-1 invariant); all GPU runs execute in an isolated workcopy. |

---

## 3. Explicit Resolution of `dens_g1_checkpoint.md` §4 Action Items

Every pre-wiring item flagged in [dens_g1_checkpoint.md](dens_g1_checkpoint.md) §4 is resolved directly in [utils/dens_slam_adapter.py](../../utils/dens_slam_adapter.py) and pinned by [scripts/dens_g2_test.py](../../scripts/dens_g2_test.py):

1. **Quaternion-oriented surfel normals for merge gating (`§4.1`)**:
   - Unoriented kNN PCA normals have arbitrary $\pm \mathbf{n}$ sign flips, which caused `DENS-G1`'s unaligned CPU audit to over-reject flat coplanar pairs (`align_normal_signs=False`) while `align_normal_signs=True` risks collapsing genuinely anti-parallel thin-wall faces.
   - `quaternions_to_oriented_normals(quats)` computes the exact 3rd column of 2DGS `build_rotation(q)` (`utils/general_utils.py:78-99`, `scene/gaussian_model.py:430-432`) for unit `[w, x, y, z]` quaternions:
     $$\mathbf{n} = \big[\,2(xz + wy),\; 2(yz - wx),\; 1 - 2(x^2 + y^2)\,\big]^\top.$$
   - `adapt_merge_candidates` extracts oriented normals from `GaussianModel._rotation` and runs curvature-aware merge gating with `align_normal_signs=False` (via an `O(N log N)` sorted `reduceat` path verified bit-identical to `utils/dens_adaptive.py:select_curvature_aware_merge_candidates`). Parallel coplanar surfels (`+z, +z`) merge with relaxed flat scale limit, while anti-parallel thin-wall surfels (`+z, -z`) and curved edges are strictly rejected.
2. **Borderline-credibility triggers `[0.55, 0.65)` (`§4.2`)**:
   - The dual thresholds (`tau_static_spawn=0.55` for extend admission/quarantine vs `tau_static_densify=0.65` for clone/split) are preserved transparently and logged in `adapt_densify_masks` telemetry (`suppressed_low_cred`, `suppressed_out_fov`, `retained_triggers`).
3. **Persistent surfel/voxel ID tracking for `OcclusionReleaseTracker` & `DelayedFusionBuffer` (`§4.3–4.4`)**:
   - `PersistentIdTracker` assigns monotonic `int64` surfel IDs across `extend_xyz` (`on_extend`), clone/split (`on_clone`, `on_split`), merge (`on_merge`), and prune (`on_prune`) under `threading.RLock`, plus deterministic 3D voxel hash IDs (`spatial_voxel_ids`) for spatial fallback.
   - `track_occlusion_release` feeds these persistent IDs directly into hardened `OcclusionReleaseTracker.update_by_ids`, eliminating pixel-drift false triggers under camera motion. `filter_extend_candidates` wraps hardened `DelayedFusionBuffer.step` (with same-frame voxel deduplication and `RLock`-protected buffer size accounting).
4. **Fixed-`N` / `max_gaussians` budget cap enforcement (`§3 & §4`)**:
   - `enforce_densify_budget_cap` inside `adapt_densify_masks` computes remaining slot headroom `headroom = max(0, max_gaussians - current_n)`. Because each clone adds `+1` surfel and each `N=2` split adds `+(split_n - 1) = +1` net surfel, when total requested net growth exceeds `headroom`, candidates are deterministically truncated by descending `eff_grad` (with stable index tie-break), guaranteeing `current_n + net_added <= max_gaussians` for exact equal-`N` / equal-budget comparisons.

---

## 4. Module D Interoperability & Isolated `ABL-DBG` Contract

`utils/dens_slam_adapter.py` exposes a clean, decoupled credibility interface (`extract_static_credibility` and `resolve_credibility_maps`):
- **With Module D (`credibility_source='module_d'` or `'auto'`)**: Accepts optional per-pixel posterior `q_hat` (`H×W` float in `[0, 1]`) or per-surfel static credibility from Module D (`utils/cred_slam_adapter.py` / `utils/cred_dynamic.py`), supporting raw NumPy arrays, optional CPU PyTorch tensors (via duck-typed `.detach().cpu().numpy()`), dicts (`{"q_hat": ...}` or `{"static_cred": ...}`), or duck-typed output objects (`.q_hat` / `.static_cred`).
- **Isolated Module G ablation (`credibility_source='uniform'` or `static_cred=None`)**: Deterministically substitutes uniform `1.0` credibility everywhere (`0` Module D runtime dependency), enabling clean `G`-only and `B+G` arms in the `2^3` factorial matrix (`ABL-DBG`, Goal `G17`).

---

## 5. Planned CLI Flag Lifecycle (`[DENS-G2, experimental]`, Default OFF)

All 6 planned flags default to OFF / inert passthrough and carry `[DENS-G2, experimental]` in `help=`:
1. `--dens_g2_mode` (`choices=['off', 'curv_init', 'gated_densify', 'full']`, `default='off'`, `[DENS-G2, experimental]`)
2. `--dens_g2_credibility_source` (`choices=['auto', 'uniform', 'module_d']`, `default='auto'`, `[DENS-G2, experimental]`)
3. `--dens_g2_e_tol_m` (`type=float`, `default=0.02`, `[DENS-G2, experimental]`)
4. `--dens_g2_tau_static_densify` (`type=float`, `default=0.65`, `[DENS-G2, experimental]`)
5. `--dens_g2_max_gaussians` (`type=int`, `default=0` [0 = uncapped], `[DENS-G2, experimental]`)
6. `--dens_g2_quarantine_hits` (`type=int`, `default=2`, `[DENS-G2, experimental]`)

---

## 6. Pre-GPU CPU Verification Pinned (`scripts/dens_g2_test.py`)

Command: `CUDA_VISIBLE_DEVICES="" python3 scripts/dens_g2_test.py` (6/6 PASS, `0` GPU):
1. AST & zero-core-edits gate: `utils/dens_slam_adapter.py` `max_fn_len = 85 <= 150`, `0` CUDA/ROS imports, `0` edits to core SLAM files.
2. `mode='off'` exact passthrough across init scales, spawn filter, densify masks, merge candidates, delayed fusion, and occlusion release.
3. Quaternion-to-oriented-normal parity (`max_err = 7.77e-16` vs 2DGS `build_rotation[:, :, 2]`) + oriented merge gating (rejects anti-parallel thin walls, accepts parallel flat pairs, bit-exact with reference `select_curvature_aware_merge_candidates`).
4. `100%` suppression of out-of-FoV & low-credibility triggers while retaining static-FoV triggers, plus Module D `q_hat` dict/object vs uniform `1.0` (`ABL-DBG`) parity.
5. Budget cap conservation (`current_n + net_added <= max_gaussians`), `PersistentIdTracker` compaction/allocation, and `DelayedFusionBuffer` + `OcclusionReleaseTracker.update_by_ids` under `RLock` concurrency.
6. Pure-CPU pinned 1-thread latency P95 `<= 15.0 ms` across all 4 hooks (`init_2k` mean `7.53 ms` / P95 `7.75 ms`; `fov_2kx32` mean `5.59 ms` / P95 `5.97 ms`; `densify_100k` mean `3.10 ms` / P95 `3.54 ms`; `merge_20k` mean `4.15 ms` / P95 `4.41 ms`).
