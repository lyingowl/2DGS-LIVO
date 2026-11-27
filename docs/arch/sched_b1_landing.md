# Architect Landing Note — SCHED-B1

- **Task / Experiment ID**: `SCHED-B1` (Phase 2 Round 1, mapped to [goal_tree.md](../../research/goal_tree.md) row `G14` / Module B)
- **Date (UTC)**: 2026-11-23
- **Resource Class**: Pure CPU (`CUDA_VISIBLE_DEVICES=""`), 0 GPU training, 0 ROS master, 0 core SLAM code changes
- **Pre-registration**: [sched_b1_prereg.md](../graduation/sched_b1_prereg.md)

---

## 1. Baseline Code-Health Metrics (`python3 research/tools/code_metrics.py`)

```text
train_slam.py                      lines=  7339 flags= 241 longest=[(3109, 'training'), (372, 'training_report')]
ros_bridge.py                      lines=  1319 flags=   0 longest=[(264, '_pc_callback_impl'), (168, '_sync_callback_impl')]
replay_bridge.py                   lines=   967 flags=   0 longest=[(156, '_load'), (118, '_load')]
scene/__init__.py                  lines=  2201 flags=   0 longest=[(404, '_ingest_loop_impl'), (143, '__init__')]
scene/gaussian_model.py            lines=  1285 flags=   0 longest=[(169, '_merge_close_points_impl'), (102, 'extend_xyz')]
gaussian_renderer/__init__.py      lines=   286 flags=   0 longest=[(199, 'render'), (17, '_get_or_realloc_buffer')]
scripts/ {'entries': 379, 'tests': 92, 'runners': 19} utils modules 40
```

Budget invariants for `SCHED-B1` (per [code_health.md](../../research/code_health.md)):
- Core SLAM entrypoints (`train_slam.py`, `ros_bridge.py`, `replay_bridge.py`, `scene/__init__.py`, `scene/gaussian_model.py`, `gaussian_renderer/__init__.py`) and frozen `output/stage_sota/gs_a6/source/repo`: **`0` net line change, `0` net flag change (`3109`-line `training()` untouched)**.

---

## 2. Landing Locations & Interface Contract

| Component | Path | Budget / Design Rule |
| --- | --- | --- |
| Scheduler module | [sched_budget.py](../../utils/sched_budget.py) | Standalone Python + NumPy CPU module (`utils_modules: 40 -> 41`); **every function/method `<= 150` lines**; 0 CUDA/ROS imports; duck-type compatible with `scene.representative_replay.RepresentativeReplayPool` (`offer`, `sample`, `sample_meta`, `size`, `uids`, `members`, `events`, `stats`) & `scene.train_budget_priority.UnderbudgetSelector` |
| Unit / invariant suite | [test_sched_b1.py](../../scripts/tests/test_sched_b1.py) | Standalone CPU tests pinning score monotonicity, IS algebraic unbiasedness, gradient conflict projection $\langle g', g_h \rangle \ge 0$, `legacy_b5` bit-exact equivalence, and starvation-floor bounds (`scripts/ entries: 379 -> 380` via `tests/`) |
| Trace simulation runner | [run_sched_b1_sim.py](../../output/graduation/sched_b1/run_sched_b1_sim.py) | Offline 5-arm replay/scheduling benchmark on frozen Oxford (`OXF-FULL-B1-R4`) & D01 (`a6_qc`) traces |

## 3. CLI Flag Lifecycle

- **New flags added in `SCHED-B1`**: `None` (`0` edits to `train_slam.py`; wiring `utils/sched_budget.py` behind `[SCHED-B2, experimental]` flags is deferred to Phase 2 GPU integration `SCHED-B2`).

## 4. Existing Behavior Pinned

1. `ForgettingAwareReplayPool(mode="legacy_b5")` must bit-exact reproduce [RepresentativeReplayPool](../../scene/representative_replay.py) (`offers`, `replaced`, `rejected_new`, final `32/32` member UIDs and eviction sequence) on synthetic streams and on both frozen traces (`OXF-FULL-B1-R4` `32/32` & `112 rejected_new`; `D01 a6_qc` `32/32` & `11 rejected_new`).
2. `ForgettingAwareReplayPool` preserves CPU thread safety (`threading.RLock`) on pool mutation/sampling (`offer`, `sample`, `sample_meta`, `note_update`, `events`, `stats`, `members`), deterministic RNG replay contracts (`sample(u)`), and bounded pool capacity (`capacity=32`). `ThreeTierBudgetScheduler` and `size()`/`uids()` run single-threaded in CPU simulation `SCHED-B1` and must either acquire `RLock` or stay training-thread-confined before multi-threaded `SCHED-B2` wiring.
