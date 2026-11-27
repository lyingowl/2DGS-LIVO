# Architect Close Checkpoint — DENS-G2

- **Task / Experiment ID**: `DENS-G2` (Phase 2 GPU Integration Round 3, mapped to [goal_tree.md](../../research/goal_tree.md) row `G16` / Innovation III / Module G)
- **Date (UTC)**: 2026-11-26
- **Landing Note**: [dens_g2_landing.md](dens_g2_landing.md)
- **Pre-registration**: [dens_g2_prereg.md](../graduation/dens_g2_prereg.md)
- **Report**: [dens_g2_report.md](../graduation/dens_g2_report.md)
- **Dossier**: [DENS-G2/meta.md](../../research/experiments/closed/DENS-G2/meta.md)
- **Verdict**: **`waiver(bounded Phase 2 multi-module CLI/hook additions; training() shrank -28 lines to 3072 <= 3100 and _merge_close_points_impl shrank -11 lines to 158 <= 169)`** — Pre-GPU independent Code-Health & Parity Gate passed cleanly (`[gate PASS]`); `G16` remains **`open`** (`closed_limited` on Stage 1 single-seed Oxford).

---

## 1. Code-Health Metrics Diff (`python3 research/tools/code_metrics.py`)

Snapshot measured directly at Stage 1 close (`2026-11-26`):

```text
train_slam.py                      lines=  7503 flags= 254 longest=[(3072, 'training'), (372, 'training_report')]
ros_bridge.py                      lines=  1325 flags=   0 longest=[(264, '_pc_callback_impl'), (171, '_sync_callback_impl')]
replay_bridge.py                   lines=   967 flags=   0 longest=[(156, '_load'), (118, '_load')]
scene/__init__.py                  lines=  2210 flags=   0 longest=[(412, '_ingest_loop_impl'), (144, '__init__')]
scene/gaussian_model.py            lines=  1515 flags=   0 longest=[(158, '_merge_close_points_impl'), (118, 'extend_xyz')]
gaussian_renderer/__init__.py      lines=   286 flags=   0 longest=[(199, 'render'), (17, '_get_or_realloc_buffer')]
scripts/ {'entries': 386, 'tests': 92, 'runners': 19} utils modules 47
```

| File / Metric | Pre-Phase-2-GPU Baseline (`dens_g1_checkpoint.md`) | Post-`SCHED-B2` Baseline | Close Checkpoint (`phase2_dbg` joint `B+D+G`) | DENS-G2 Attribution / Budget Status |
| --- | ---: | ---: | ---: | --- |
| `train_slam.py` lines | `7339` | `7343` | **`7503`** | `+160` combined `CRED-D2` + `DENS-G2` (`12` CLI flags + 2 extracted helpers `_compute_weighted_rgb_loss=51`, `_run_densify_and_merge_step=36`); **waiver** (user-approved Phase 2 joint wiring) |
| `train_slam.py` longest fn `training()` | `3109` | `3100` | **`3072`** | **`-28` net shrinkage** (`<= 3100`, **PASS** — zero `training()` growth waiver needed) |
| `train_slam.py` CLI flags | `241` | `241` | **`254`** | `+6` `[DENS-G2, experimental]` default-OFF flags (plus `+6` `[CRED-D2, experimental]` + `+1` parser count) — **PASS** |
| `scene/gaussian_model.py` lines | `1285` | `1285` | **`1515`** | `+230` lines (owned by `DENS-G2`: 8 short helpers `<= 45` lines + hooks in `create_from_pcd`, `extend_xyz`, `training_setup`, `prune_points`, `densification_postfix`, `densify_and_split/clone/prune`, `add_densification_stats`, `append_merged_points`, `_merge_close_points_impl`) |
| `scene/gaussian_model.py` longest fn `_merge_close_points_impl` | `169` | `169` | **`158`** | **`-11` net shrinkage** (`<= 169`, **PASS**); `extend_xyz` = `118 <= 150` |
| `ros_bridge.py` / `scene/__init__.py` | `1319` / `2201` | `1319` / `2201` | `1325` / `2210` | `0` lines edited by `DENS-G2` (`+6` / `+9` owned by `CRED-D2`) |
| `replay_bridge.py` / `gaussian_renderer/__init__.py` | `967` / `286` | `967` / `286` | `967` / `286` | `0` delta (**PASS**) |
| Frozen repos (`gs_a6/source/repo`, `oxford_spires/integration/source/repo`, `cross_dataset/oxford_spires/sched_b2/`) | Frozen | Frozen | Frozen | `0` changes (**PASS**) |
| `utils/dens_slam_adapter.py` | — | — | **new** | Pure CPU (`0` torch/CUDA/ROS imports); AST max fn length **`85 <= 150`** (`adapt_densify_masks`) — **PASS** |
| `scripts/dens_g2_test.py` | — | — | **new** | Strictly `<id>_*` named; **`7/7` PASS** (pure CPU, 4-hook P95 `<= 7.83 ms <= 15.0 ms`) — **PASS** |

---

## 2. Owned Modules & Function-Size Audit

| Path | Role | Size / Max Fn Length | Verification |
| --- | --- | --- | --- |
| [utils/dens_slam_adapter.py](../../utils/dens_slam_adapter.py) | Pure-CPU Module G online adapter wrapping [utils/dens_adaptive.py](../../utils/dens_adaptive.py): `quaternions_to_oriented_normals`, `PersistentIdTracker`, `spatial_voxel_ids`, `enforce_densify_budget_cap`, `DensificationSlamAdapter` (`adapt_extend_init_scales`, `filter_extend_candidates`, `adapt_densify_masks`, `adapt_merge_candidates`, `track_occlusion_release`) | `max_fn_len = 85 <= 150`; `0` torch/CUDA/ROS imports | **PASS** |
| [scene/gaussian_model.py](../../scene/gaussian_model.py) | Wired `set_dens_g2_adapter`, aligned `_surfel_ids` / `_visible_views` / `_surfel_kappa` lifecycle across bootstrap/extend/clone/split/prune/merge, 2D camera `q_hat` projection sampler `_sample_surfel_credibility`, and oriented-normal merge filter `_apply_merge_normal_filter` | Every new helper `<= 45` lines; `_merge_close_points_impl` shrank `169 -> 158` | **PASS** |
| [scripts/dens_g2_test.py](../../scripts/dens_g2_test.py) | Pure-CPU AST, `GaussianModel` hook wiring & `mode='off'` passthrough, quaternion normal parity (`max_err=7.77e-16`), Module D `q_hat` (`auto`/`uniform`/`module_d` fail-fast), budget cap conservation, ID-tracked `DelayedFusionBuffer`/`OcclusionReleaseTracker`, and 4-hook CPU latency gate | `7/7` PASS (`dens_g1_test.py` `7/7` PASS) | **PASS** |

---

## 3. CLI Flag Lifecycle Ledger (`[DENS-G2, experimental]`)

All 6 flags in `train_slam.py` remain default-OFF and tagged `[DENS-G2, experimental]` in `help=`:

1. `--dens_g2_mode` (`choices=['off', 'curv_init', 'gated_densify', 'full']`, `default='off'`) — **`experimental`** (keep for Stage 1 NVS/geometry tuning & Stage 2 D01)
2. `--dens_g2_credibility_source` (`choices=['auto', 'uniform', 'module_d']`, `default='auto'`) — **`experimental`** (validated: `uniform` on `g1`/`bg` for isolated `ABL-DBG`; `module_d` on `bdg` with live Module D `q_hat`)
3. `--dens_g2_e_tol_m` (`type=float`, `default=0.02`) — **`experimental`** (primary tuning knob for geometry-vs-PSNR trade-off on unbounded outdoor scenes)
4. `--dens_g2_tau_static_densify` (`type=float`, `default=0.65`) — **`experimental`** (keep for Stage 2 D01 dynamic gating)
5. `--dens_g2_max_gaussians` (`type=int`, `default=0`) — **`experimental`** (validated: strictly held `g1`/`bg`/`bdg` below `613,056` / `593,098` caps with `0` violations)
6. `--dens_g2_quarantine_hits` (`type=int`, `default=2`) — **`experimental`** (keep for Stage 2 D01 `DelayedFusionBuffer` extend quarantine)

---

## 4. Dead / Duplicated Code Audit & Open Technical Debt

- **Dead / duplicated code found**: None introduced by `DENS-G2`. Vectorized `_select_oriented_merge_vectorized` and `_estimate_local_geometry_fast` in `utils/dens_slam_adapter.py` are pinned bit-identical (`< 1e-12` / exact group equality) to `utils/dens_adaptive.py` by `scripts/dens_g2_test.py` while keeping all 4 online CPU hooks `< 8 ms` P95.
- **Open items before `G16` can graduate from `open` / `closed_limited`**:
  1. **Direct `b0_r2` TLS baseline (`not_measured`)**: Optionally run a depth-only export from persisted `output/graduation/sched_b2/b0_r2/terminal_checkpoint/terminal_007213.pth` to pair directly with `g1` TLS (`chamfer=0.5745 m`, `F1@0.10=0.5480`).
  2. **Stage 2 M3DGR D01 (`not_measured`)**: Requires mounting `/media/zcyf/新加卷` or supplying `Dynamic01.bag` to measure post-occlusion ghosting (`-30%` target) and online `DelayedFusionBuffer` / `OcclusionReleaseTracker` recovery.
  3. **Geometry-vs-PSNR tuning**: Investigate slightly looser `e_tol_m` (e.g. `0.03–0.04 m`) or adaptive far-field `r_max_m` so Oxford retains the `-14%` to `-29%` TLS accuracy gain without conceding `-0.26` to `-0.71 dB` `in23` PSNR.
  4. **Pre-existing `GS-A5` non-RGB `:cloud:` shutdown-drain race**: Still present in frozen `oxf_full_b1_r3` (`g1`/`bg`/`bdg` + `b3a`); unrelated to `DENS-G2` (`248/248` RGB attribution clean).
