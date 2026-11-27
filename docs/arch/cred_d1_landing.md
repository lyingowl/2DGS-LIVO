# Architect Landing Note — CRED-D1

- **Task / Experiment ID**: `CRED-D1` (Phase 2 Round 2, mapped to [goal_tree.md](../../research/goal_tree.md) row `G15`, Innovation I / Module D)
- **Date (UTC)**: 2026-11-24
- **Resource Class**: Pure CPU (`CUDA_VISIBLE_DEVICES=""`), 0 GPU training, 0 ROS master, 0 core SLAM code changes
- **Pre-registration**: [cred_d1_prereg.md](../graduation/cred_d1_prereg.md)

---

## 1. Baseline Code-Health Metrics (`python3 research/tools/code_metrics.py`)

```text
train_slam.py                      lines=  7339 flags= 241 longest=[(3109, 'training'), (372, 'training_report')]
ros_bridge.py                      lines=  1319 flags=   0 longest=[(264, '_pc_callback_impl'), (168, '_sync_callback_impl')]
replay_bridge.py                   lines=   967 flags=   0 longest=[(156, '_load'), (118, '_load')]
scene/__init__.py                  lines=  2201 flags=   0 longest=[(404, '_ingest_loop_impl'), (143, '__init__')]
scene/gaussian_model.py            lines=  1285 flags=   0 longest=[(169, '_merge_close_points_impl'), (102, 'extend_xyz')]
gaussian_renderer/__init__.py      lines=   286 flags=   0 longest=[(199, 'render'), (17, '_get_or_realloc_buffer')]
scripts/ {'entries': 380, 'tests': 92, 'runners': 19} utils modules 41
```

Budget invariants for `CRED-D1` (per [code_health.md](../../research/code_health.md)):
- Core SLAM entrypoints (`train_slam.py`, `ros_bridge.py`, `replay_bridge.py`, `scene/__init__.py`, `scene/gaussian_model.py`, `gaussian_renderer/__init__.py`) and frozen `output/stage_sota/gs_a6/source/repo`: **`0` net line change, `0` net flag change (`3109`-line `training()` untouched)**.

---

## 2. Landing Locations & Interface Contract

| Component | Path | Budget / Design Rule |
| --- | --- | --- |
| Credibility module | [cred_dynamic.py](../../utils/cred_dynamic.py) | Standalone Python + NumPy + OpenCV (`cv2`) CPU module (`utils modules: 41 -> 42`); **every function/method `<= 150` lines**; `0` `torch`/CUDA/ROS imports; exports per-pixel posterior $\hat q_t$, 3-state labels (`STATE_STATIC/UNCERTAIN/DYNAMIC`), and scalar frame credibility $C_i \in [0, 1]$ compatible with [sched_budget.py](../../utils/sched_budget.py) |
| Unit / invariant suite | [cred_d1_test.py](../../scripts/cred_d1_test.py) | Named strictly `<id>_*` per `code_health.md` (`scripts/ entries: 380 -> 381`); verifies 0 CUDA/ROS imports, `OdomDeSawtoothFilter`, analytic $J_d$ vs finite differences, $\chi^2_2$ nominal FPR calibration, adaptive $\Sigma_r$ monotonicity, §4.2 soft-posterior risk bound, and `TemporalCredibilityMap` hysteresis + `threading.RLock` safety |
| Benchmark runner | `output/graduation/cred_d1/run_cred_d1_bench.py` | Pure-CPU 5-arm zero-semantic benchmark on frozen `output/graduation/diag_d/d02_eval_pairs.npz` (`84` frames) |

## 3. CLI Flag Lifecycle

- **New flags added in `CRED-D1`**: `None` (`0` edits to `train_slam.py`, `flags = 241 -> 241`; wiring behind `[CRED-D2, experimental]` flags deferred to Phase 2 GPU round `CRED-D2`).

## 4. Existing Behavior Pinned

1. Baseline configuration (`sigma_f=1.0, winsize=15, iterations=3`, no adaptive inflation / no warp-photo fusion / no temporal accumulation) must anchor `DIAG-D` `Arm3a_MahalanobisChi2_Prior` (`AUROC_global = 0.6917` sparse, `fpr_stat42@chi2_95 = 0.1251`) within `< 1e-4`.
2. `OdomDeSawtoothFilter` and `TemporalCredibilityMap` guard internal mutable state (`_last_accepted_ns`, `_log_odds`, `_prev_w2c`) with `threading.RLock` for safe integration into multi-threaded `ros_bridge.py` / `train_slam.py` in `CRED-D2`.
3. `apply_optional_semantic_prior` is strictly opt-in and never called inside zero-semantic pipeline paths.
