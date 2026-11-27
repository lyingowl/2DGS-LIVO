# Architect Landing Note — SCHED-B2

- **Task / Experiment ID**: `SCHED-B2` (Phase 2 GPU Integration Round 1, mapped to [goal_tree.md](../../research/goal_tree.md) row `G14` / Module B)
- **Date (UTC)**: 2026-11-24
- **Resource Class**: CPU parity gate (`scripts/sched_b2_test.py`) → User-authorized GPU Pilot Stage 1 (`<= 25 min`, RTX 3060 Laptop 6 GB)
- **Pre-registration**: [sched_b2_prereg.md](../graduation/sched_b2_prereg.md)
- **Governance Gate (`protocol.md` §2a)**: **Awaiting explicit user approval** before any edit to `train_slam.py` or CUDA launch (`0` core edits / `0` GPU executed at landing note authoring).

---

## 1. Baseline Code-Health Metrics (`python3 research/tools/code_metrics.py`)

```text
train_slam.py                      lines=  7339 flags= 241 longest=[(3109, 'training'), (372, 'training_report')]
ros_bridge.py                      lines=  1319 flags=   0 longest=[(264, '_pc_callback_impl'), (168, '_sync_callback_impl')]
replay_bridge.py                   lines=   967 flags=   0 longest=[(156, '_load'), (118, '_load')]
scene/__init__.py                  lines=  2201 flags=   0 longest=[(404, '_ingest_loop_impl'), (143, '__init__')]
scene/gaussian_model.py            lines=  1285 flags=   0 longest=[(169, '_merge_close_points_impl'), (102, 'extend_xyz')]
gaussian_renderer/__init__.py      lines=   286 flags=   0 longest=[(199, 'render'), (17, '_get_or_realloc_buffer')]
scripts/ {'entries': 382, 'tests': 92, 'runners': 19} utils modules 43
```

---

## 2. Planned Landing Places & Interface Contract (Pre-Approval Blueprint)

| Component | Target Path | Design & Budget Contract (`code_health.md`) |
| --- | --- | --- |
| Adapter module (new) | `utils/sched_slam_adapter.py` | Wraps hardened [utils/sched_budget.py](../../utils/sched_budget.py) (`ForgettingAwareReplayPool`, `ThreeTierBudgetScheduler`); handles camera priority sampling, leave-window PSNR snapshot hooks, and optional IS loss weighting; **all functions `<= 150` lines**; 0 ROS/CUDA modifications outside adapter helpers (`utils_modules: 43 -> 44`). |
| `train_slam.py` hook (a) | `training()` (`L3866-3877`) | Replace the 12-line inline `RepresentativeReplayPool` init block with a 1-line `build_replay_pool(slam_args)` call (net **shrinkage** inside `training()`, keeping `training() <= 3109` lines so **no `training()` growth waiver is needed**). |
| `train_slam.py` hook (b) | `BudgetAllocator` (`L261-285, L442-506`) | Delegate replay draw/selection/stat logging to `utils/sched_slam_adapter.py` when `--sched_b2_mode != off`; keep exact `GS-B5` / `B1` RNG streams & behavior when `off`. |
| `train_slam.py` hook (c) | Optimization step (training thread) | 1-line `note_update(..., error_ema=loss)` feedback & optional IS scalar sample-weight scaling when `--sched_b2_use_is_weights` is enabled; keep `--sched_b2_mode off` gradient/step identical. |
| `scene/__init__.py` | Untouched (`0` lines changed) | Preserve existing `self._replay_pool.offer(evicted)` call at `scene/__init__.py:599`; `ForgettingAwareReplayPool.offer(cam)` is duck-type compatible without modifying `CameraProvider`. |
| Frozen reference | `output/stage_sota/gs_a6/source/repo` | Untouched (`0` changes per TB-1 invariant); `SCHED-B2` runs use a `workcopy` branched after user approval + close checkpoint. |
| Pre-GPU parity test | `scripts/sched_b2_test.py` | Strictly named `<id>_*` (`scripts/ entries: 382 -> 383`); pure CPU test pinning `--sched_b2_mode off` bit-equivalence with `RepresentativeReplayPool` / `BudgetAllocator` and exercising adapter IS/tier/snapshot hooks before any CUDA launch. |

- **Scope & Waiver Request (`train_slam.py` net lines)**: Adding 5 CLI flags (`<= 20` net lines across parser definitions minus inline shrinkage in `training()`) requires a bounded CLI-flag net-line waiver (`<= +20` lines, `longest fn training()` strictly `<= 3109`), requested upfront here for user sign-off alongside GPU approval.

---

## 3. CLI Flag Lifecycle (`[SCHED-B2, experimental]`, Default OFF)

All 5 planned flags live behind `default=False`/`default='off'` and carry `[SCHED-B2, experimental]` in `help=`:
1. `--sched_b2_mode` (`choices=['off', 'forgetting_pool', 'three_tier']`, `default='off'`, `[SCHED-B2, experimental]`)
2. `--sched_b2_use_is_weights` (`action='store_true'`, `default=False`, `[SCHED-B2, experimental]`)
3. `--sched_b2_u_floor` (`type=int`, `default=6`, `[SCHED-B2, experimental]`)
4. `--sched_b2_p_replay_base` (`type=float`, `default=0.35`, `[SCHED-B2, experimental]`)
5. `--sched_b2_snapshot_every` (`type=int`, `default=0`, `[SCHED-B2, experimental]` — paired $\mathrm{PSNR}_{\mathrm{leave}}$ measurement hook for both `B0` and `B1`)

---

## 4. Pre-Wiring Hardening Verification

All 3 prerequisite hardening suites from `SCHED-B1` / `CRED-D1` / `DENS-G1` checkpoints were completed cleanly on CPU prior to `SCHED-B2` intake:
- [utils/sched_budget.py](../../utils/sched_budget.py): removed redundant `+ float(eps)` in `project_historical_gradient`, aligned `float32` telemetry after dtype cast, guarded `ForgettingAwareReplayPool.size()/uids()` + `ThreeTierBudgetScheduler` with `RLock`, forwarded all pool hyperparameters in `select_next` (`7/7` PASS in [test_sched_b1.py](../../scripts/tests/test_sched_b1.py), `max_fn_len = 82`).
- [utils/cred_dynamic.py](../../utils/cred_dynamic.py) (`7/7` PASS, `max_fn_len = 106`) & [utils/dens_adaptive.py](../../utils/dens_adaptive.py) (`7/7` PASS, `max_fn_len = 72`): all §4 items cleared cleanly.
