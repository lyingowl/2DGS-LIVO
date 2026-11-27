# Architect Landing Note — DENS-G1

- **Task / Experiment ID**: `DENS-G1` (Phase 2 Round 3, mapped to [goal_tree.md](../../research/goal_tree.md) row `G16`, Innovation III / Module G)
- **Date (UTC)**: 2026-11-24
- **Resource Class**: Pure CPU (`CUDA_VISIBLE_DEVICES=""`), 0 GPU training, 0 ROS master, 0 core SLAM code changes
- **Pre-registration**: [dens_g1_prereg.md](../graduation/dens_g1_prereg.md)

---

## 1. Baseline Code-Health Metrics (`python3 research/tools/code_metrics.py`)

Snapshot taken at close of `CRED-D1` / opening of `DENS-G1`:

```text
train_slam.py                      lines=  7339 flags= 241 longest=[(3109, 'training'), (372, 'training_report')]
ros_bridge.py                      lines=  1319 flags=   0 longest=[(264, '_pc_callback_impl'), (168, '_sync_callback_impl')]
replay_bridge.py                   lines=   967 flags=   0 longest=[(156, '_load'), (118, '_load')]
scene/__init__.py                  lines=  2201 flags=   0 longest=[(404, '_ingest_loop_impl'), (143, '__init__')]
scene/gaussian_model.py            lines=  1285 flags=   0 longest=[(169, '_merge_close_points_impl'), (102, 'extend_xyz')]
gaussian_renderer/__init__.py      lines=   286 flags=   0 longest=[(199, 'render'), (17, '_get_or_realloc_buffer')]
scripts/ {'entries': 381, 'tests': 92, 'runners': 19} utils modules 42
```

Budget invariants for `DENS-G1` (per [code_health.md](../../research/code_health.md)):
- Core SLAM entrypoints (`train_slam.py`, `ros_bridge.py`, `replay_bridge.py`, `scene/__init__.py`, `scene/gaussian_model.py`, `gaussian_renderer/__init__.py`) and frozen `output/stage_sota/gs_a6/source/repo`: **`0` net line change, `0` net flag change (`3109`-line `training()` untouched)**.

---

## 2. Landing Locations & Interface Contract

| Component | Path | Budget / Design Rule |
| --- | --- | --- |
| Adaptive densification module | [dens_adaptive.py](../../utils/dens_adaptive.py) | Standalone Python + NumPy + SciPy (`cKDTree`) CPU module (`utils modules: 42 -> 43`); **every function/method `<= 150` lines**; `0` `torch`/CUDA/ROS imports; exports curvature-bounded scale init, variational density allocation, credibility/FoV/anisotropy-gated clone/split, `RLock`-guarded `DelayedFusionBuffer`, curvature-aware merge gating, and `OcclusionReleaseTracker` (E1) |
| Unit / invariant suite | [dens_g1_test.py](../../scripts/dens_g1_test.py) | Named strictly `<id>_*` per `code_health.md` (`scripts/ entries: 381 -> 382`); verifies 0 CUDA/ROS imports, $e_{\mathrm{geom}} \le e_{\mathrm{tol}}$, exact `2/3` slope & Hölder $E(n^*) < E(n_{\text{unif}})$, credibility/visibility gating, quarantine promotion/expiry, flat-merge guard, and E1 release trigger |
| Benchmark runner | `output/graduation/dens_g1/run_dens_g1_bench.py` | Pure-CPU 5-arm offline benchmark on frozen Oxford (`terminal_009657.pth`) & D01 (`terminal_004462.pth` + `pair_live.jsonl` + `semantic_detections.json`) |

## 3. CLI Flag Lifecycle

- **New flags added in `DENS-G1`**: `None` (`0` edits to `train_slam.py`, `flags = 241 -> 241`; GPU hook integration behind `[DENS-G2, experimental]` flags deferred to `DENS-G2`).

## 4. Existing Behavior Pinned

1. Baseline `G1_Baseline_Current` must anchor `DIAG-G` (`Oxford R=0.60 m` slope `0.304215`, `k=16` `e_geom > 0.05m = 0.275322`; `D01` `11,607` out-of-FOV unprojected surfels under exact `DIAG-G` `15.0 m` far bound) within `<= 2e-4` (exact counts `0` diff).
2. `DelayedFusionBuffer` and `OcclusionReleaseTracker` guard mutable quarantine/occlusion state with `threading.RLock`.
3. `G3_CurvOptimalBudgetRealloc` & `G5_DensG1_Full` must strictly conserve total surfel budget (`total_n == N_orig` for both Oxford `644,947` and D01 `305,129`).
