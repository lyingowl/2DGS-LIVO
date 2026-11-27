# Architect Checkpoint — SCHED-B1

- **Task / Experiment ID**: `SCHED-B1` (Phase 2 Round 1, `G14` / Module B standalone implementation & trace ablation)
- **Landing Note**: [sched_b1_landing.md](sched_b1_landing.md)
- **Pre-registration**: [sched_b1_prereg.md](../graduation/sched_b1_prereg.md)
- **Report**: [sched_b1_report.md](../graduation/sched_b1_report.md)
- **Verdict**: **`ok`** (zero core SLAM edits; `train_slam.py` net growth `0`; max function length in `utils/sched_budget.py` = `82` lines `<= 150`; `0` new CLI flags)

---

## 1. Code-Health Metrics Diff (`python3 research/tools/code_metrics.py`)

```text
train_slam.py                      lines=  7339 flags= 241 longest=[(3109, 'training'), (372, 'training_report')]
ros_bridge.py                      lines=  1319 flags=   0 longest=[(264, '_pc_callback_impl'), (168, '_sync_callback_impl')]
replay_bridge.py                   lines=   967 flags=   0 longest=[(156, '_load'), (118, '_load')]
scene/__init__.py                  lines=  2201 flags=   0 longest=[(404, '_ingest_loop_impl'), (143, '__init__')]
scene/gaussian_model.py            lines=  1285 flags=   0 longest=[(169, '_merge_close_points_impl'), (102, 'extend_xyz')]
gaussian_renderer/__init__.py      lines=   286 flags=   0 longest=[(199, 'render'), (17, '_get_or_realloc_buffer')]
scripts/ {'entries': 380, 'tests': 92, 'runners': 19} utils modules 41
```

| File / Metric | Landing Baseline | Close Checkpoint | Delta | Budget Rule Status |
| --- | --- | --- | ---: | --- |
| `train_slam.py` lines / longest fn / flags | `7339` / `3109` / `241` | `7339` / `3109` / `241` | `0` / `0` / `0` | PASS (0 net growth) |
| `ros_bridge.py` lines | `1319` | `1319` | `0` | PASS |
| `replay_bridge.py` lines | `967` | `967` | `0` | PASS |
| `scene/__init__.py` lines | `2201` | `2201` | `0` | PASS |
| `scene/gaussian_model.py` lines | `1285` | `1285` | `0` | PASS |
| `gaussian_renderer/__init__.py` lines | `286` | `286` | `0` | PASS |
| `output/stage_sota/gs_a6/source/repo` | frozen TB-1 | untouched | `0` | PASS |
| `utils/*.py` modules | `40` | `41` (`utils/sched_budget.py`) | `+1` | Longest fn = `82` lines (`<= 150`) |
| `scripts/` entries | `379` | `380` (`+scripts/tests/test_sched_b1.py`) | `+1` | Referenced in dossier & report |

## 2. New CLI Flags & Lifecycle

- **New CLI flags**: `None` (`flags = 241 -> 241`).

## 3. Dead / Duplicated Code Audit & Design Notes

- [utils/sched_budget.py](../../utils/sched_budget.py) directly reuses `pose_from_camera` / `pose_distance` / defaults from [scene/representative_replay.py](../../scene/representative_replay.py) rather than duplicating pose extraction; pairwise `32x32` distance matrix computation is vectorized in NumPy and cached across selection steps until window/pool membership mutates (`155.19 us` mean / `176.44 us` P95 per `select_next + note_update`).
- `ForgettingAwareReplayPool(mode="legacy_b5")` is verified bit-exact against `RepresentativeReplayPool` on both Oxford (`32/32`, `112 rejected`) and D01 (`32/32`, `11 rejected`).
- Real GPU rendering hook and CLI flags (`--sched_enabled`, etc.) intentionally deferred to a separate `SCHED-B2` round with its own Architect landing note.

## 4. `REV-SCHED-B1` Errata & Pre-Wiring Action Items (`SCHED-B2`)

All 4 non-blocking errata from independent audit [sched_b1_review.md](../graduation/sched_b1_review.md) (`6f75cca0-4947-432a-bd1f-5a1b97522cc9`, `ACCEPT WITH ERRATA`) are closed or gated prior to `SCHED-B2`:
1. **Surrogate `A5` `0.55x` scale factor** ([run_sched_b1_sim.py](../../output/graduation/sched_b1/run_sched_b1_sim.py#L400)): Explicitly disclosed in `sched_b1_report.md` §3 & §5; real 2DGS gradient projection must not assume `0.55x` decay reduction without online GPU ablation.
2. **Projection denominator & `float32` telemetry** ([utils/sched_budget.py](../../utils/sched_budget.py#L178-L196)): Drop redundant `+ float(eps)` in line `179` (`n2_h > eps` already checked at line `178`) and evaluate `dot_after` in final dtype before `SCHED-B2` GPU wiring.
3. **Thread-safety scope** ([utils/sched_budget.py](../../utils/sched_budget.py#L311-L315), `577-761`): `sched_b1_landing.md` §4 item 2 updated; add `threading.RLock` around `ForgettingAwareReplayPool.size()/uids()` and `ThreeTierBudgetScheduler` (or confine scheduler calls strictly to the training thread) before multi-threaded `SCHED-B2`.
4. **Hygiene & parameter forwarding**: Clarified `51.9%` offer-rejection vs `52.31%` actual zero-replay in `sched_b1_prereg.md`; forward `pool`'s hyperparameters (`alpha/beta/gamma/tau_0/w_gap/d_0/e_0/w_min/w_max`) in `ThreeTierBudgetScheduler.select_next` (`718-720`) before `SCHED-B2` hyperparameter sweeps; note `scripts/tests/test_sched_b1.py` placement (`scripts/ entries: 379 -> 380`).
