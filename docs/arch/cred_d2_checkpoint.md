# Architect Close Checkpoint — CRED-D2

- **Task / Experiment ID**: `CRED-D2` (Phase 2 Integration Round 2, [goal_tree.md](../../research/goal_tree.md) row `G15` / Module D, Priority #2)
- **Date (UTC)**: 2026-11-26
- **Landing Note**: [cred_d2_landing.md](cred_d2_landing.md)
- **Pre-registration**: [cred_d2_prereg.md](../graduation/cred_d2_prereg.md)
- **Report**: [cred_d2_report.md](../graduation/cred_d2_report.md)
- **Dossier**: [CRED-D2/meta.md](../../research/experiments/closed/CRED-D2/meta.md)
- **Reviewer Sign-Off**: Pending independent `REV-CRED-D2` audit (`docs/graduation/cred_d2_review.md`)
- **Verdict**: **`waiver(bounded_cli_and_thin_bridge_hooks; training_net_shrunk)`** — `ros_bridge.py` (`+6 <= +8`) and `scene/__init__.py` (`+9 <= +12`) cleared their pre-declared thin-hook budgets; `train_slam.py` longest function `training()` **shrunk net `-37` lines (`3109 -> 3072`)** (no `training()` growth waiver needed); `utils/cred_slam_adapter.py` `max_fn_len = 112 <= 150` with `0` `torch`/CUDA/ROS imports; frozen `output/stage_sota/gs_a6/source/repo` untouched (`0` changes).

---

## 1. Code-Health Metrics Diff (`python3 research/tools/code_metrics.py`)

```text
train_slam.py                      lines=  7503 flags= 254 longest=[(3072, 'training'), (372, 'training_report')]
ros_bridge.py                      lines=  1325 flags=   0 longest=[(264, '_pc_callback_impl'), (171, '_sync_callback_impl')]
replay_bridge.py                   lines=   967 flags=   0 longest=[(156, '_load'), (118, '_load')]
scene/__init__.py                  lines=  2210 flags=   0 longest=[(412, '_ingest_loop_impl'), (144, '__init__')]
scene/gaussian_model.py            lines=  1515 flags=   0 longest=[(158, '_merge_close_points_impl'), (118, 'extend_xyz')]
gaussian_renderer/__init__.py      lines=   286 flags=   0 longest=[(199, 'render'), (17, '_get_or_realloc_buffer')]
scripts/ {'entries': 386, 'tests': 92, 'runners': 19} utils modules 47
```

| File / Metric | Landing HEAD Baseline (`cred_d1_checkpoint`) | Post-`SCHED-B2` Baseline | Post-Phase-2 (`CRED-D2` + `DENS-G2`) | Delta (`CRED-D2` owned / joint) | Budget / Invariant | Status |
| --- | ---: | ---: | ---: | --- | --- | --- |
| `ros_bridge.py` lines / `_sync_callback_impl` | `1319` / `168` | `1319` / `168` | **`1325`** / `171` | **`+6`** (`+10/-4`) / `+3` | `<= +8` net lines (`cred_d2_landing.md` §2) | **PASS** |
| `scene/__init__.py` lines / `_ingest_loop_impl` | `2201` / `404` | `2201` / `404` | **`2210`** / `412` | **`+9`** (`+27/-18`) / `+8` | `<= +12` net lines (`cred_d2_landing.md` §2); strictly outside `_cameras_lock`, train-only | **PASS** |
| `train_slam.py` longest fn `training()` | `3109` | `3100` | **`3072`** | **`-28` vs `SCHED-B2` (`-37` vs HEAD)** | `<= 3109` (net `<= 0` growth; **no `training()` waiver needed**) | **PASS** |
| `train_slam.py` lines / CLI flags *(joint `B2+D2+G2`)* | `7339` / `241` | `7343` / `241` | `7503` / `254` | `+160` lines / `+13` flags joint (`+6` `[CRED-D2, experimental]`) | Extracted module-level helpers (`_compute_weighted_rgb_loss`, `_run_densify_and_merge_step`) + pre-declared default-OFF flags | **WAIVER** |
| `replay_bridge.py` lines | `967` | `967` | `967` | `0` | `0` delta | **PASS** |
| `gaussian_renderer/__init__.py` lines | `286` | `286` | `286` | `0` | `0` delta | **PASS** |
| `output/stage_sota/gs_a6/source/repo` | Frozen TB-1 | Frozen TB-1 | Frozen TB-1 | `0` | `0` changes (TB-1 invariant) | **PASS** |
| `utils/cred_slam_adapter.py` | — | — | `max_fn_len = 112` | new module (`+1`) | `<= 150` lines/fn, `0` `torch`/CUDA/ROS imports | **PASS** |
| `scripts/cred_d2_test.py` | — | — | `6/6` PASS | new test (`+1`) | `<id>_*` naming compliant | **PASS** |

*Coordination note*: `scene/gaussian_model.py` (`1285 -> 1515`) and the `DENS-G2` portion of `train_slam.py` (`+6` flags + `_run_densify_and_merge_step`) belong to `DENS-G2` (`docs/arch/dens_g2_checkpoint.md`) and were not touched by `CRED-D2` (`0` edits to `scene/gaussian_model.py`).

---

## 2. Owned Modules & Interface Verification

| Path | Role & Key Invariants | Verification |
| --- | --- | --- |
| [cred_slam_adapter.py](../../utils/cred_slam_adapter.py) | Pure-CPU wrapper around [cred_dynamic.py](../../utils/cred_dynamic.py): `SlamCredibilityAdapter`, `build_credibility_adapter`, `pin_single_thread_cpu`, `project_points_to_depth_cpu`, fail-open `_emit_neutral` guard (prevents `inf * 0 = NaN` covariance on empty LiDAR frames), bounded LRU caches (`max_cred_cache=4096`, `max_qhat_cache=64`), `mode='off'` exact passthrough (`1.90 us/call`, zero `cv2` mutation). | `max_fn_len = 112 <= 150`, `0` GPU/ROS imports (**PASS**) |
| [ros_bridge.py](../../ros_bridge.py) | `SLAMDataBridge.__init__(..., cred_adapter=None)`, `_sync_callback_impl` odom de-sawtooth gate (`accept_odom_stamp`), `get_lidar_depth_with_metadata(..., return_cpu_points=False)` returning CPU `best['xyz']` without CUDA-to-host sync or `binding` dict mutation. | `+6` net lines, `py_compile` + AST + passthrough parity (**PASS**) |
| [scene/__init__.py](../../scene/__init__.py) | `CameraProvider.__init__(..., cred_adapter=None)`, `_ingest_loop_impl` requests `return_cpu_points=True` only when `_cred_on` and runs `process_keyframe` + `attach_to_camera` strictly **outside `_cameras_lock`** and **only when `not is_test_frame`** inside fail-open `try/except`. | `+9` net lines, `py_compile` + AST outside-lock check + `0` leaks in `bd`/`bdg` (**PASS**) |
| [cred_d2_test.py](../../scripts/cred_d2_test.py) | Pure-CPU AST, hook-presence, `mode='off'` passthrough, train-only isolation, synthetic + Module B handoff, 4-thread `RLock` concurrency, and frozen D02 `320×240` latency gate. | `6/6` PASS (`P95 = 18.38 ms` [gate `18.66 ms`] `<= 20.0 ms`); `cred_d1_test.py` `7/7` PASS (**PASS**) |

---

## 3. CLI Flag Lifecycle Ledger (`[CRED-D2, experimental]`)

All 6 new `CRED-D2` flags in `train_slam.py` (`if __name__ == "__main__":`) remain default-OFF and tagged `[CRED-D2, experimental]` in `help=`:

1. `--cred_d2_mode` (`choices=['off', 'fast_preset', 'full', 'adaptive_cov_only']`, `default='off'`) — **`experimental`** (keep open until live-SLAM P95 `<= 20.0 ms` and Track B / M3DGR D01 evaluation close `G15`)
2. `--cred_d2_odom_desawtooth` (`action='store_true'`, `default=False`) — **`experimental`** (wired in `ros_bridge.py`; `0/0` exercised on Oxford `causal_replay` which bypasses ATS; awaits live ROS / derived D01/D02 bag replay)
3. `--cred_d2_loss_weight` (`action='store_true'`, `default=False`) — **`experimental`** (validated in `bd`/`bdg`: cut TLS accuracy error `-12.7%` / `-29.3%` with `-0.212 dB` Oxford static `in23` mean trade-off)
4. `--cred_d2_soft_floor` (`type=float`, `default=0.05`) — **`experimental`** (candidate for static-scene sensitivity ablation, e.g. `0.20–0.35`, in next round)
5. `--cred_d2_feed_sched_b` (`action='store_true'`, `default=False`) — **`experimental`** (validated active `C_i -> Module B` handoff via `is_weights` shift and $\Delta_{\mathrm{forget}}$ P90 drop `+2.920 -> +1.984 / +1.699 dB`)
6. `--cred_d2_log_csv` (`type=str`, `default=''`) — **`experimental`** (currently writes 1-row run summary; extend to optional per-frame `C_i` / dynamic-ratio telemetry in follow-up)

---

## 4. Dead / Duplicated Code Audit & Open Technical Debt

- **Dead / duplicated code found**: None introduced by `CRED-D2`; extracting `_compute_weighted_rgb_loss(...)` in `train_slam.py` removed inline RGB masking duplication and reduced `training()` length below baseline (`3109 -> 3072`).
- **Open technical debt / follow-up items**:
  1. **Live-SLAM CPU P95 concurrency stretch (`29.42 ms` `bd`, `32.87 ms` `bdg` vs `<= 20.0 ms` Track B budget)**: Despite verified `cv2/OMP/OPENBLAS=1` pinning and `18.38–18.66 ms` idle D02 P95, Python GIL + concurrent training/dedup threads added `~+10 ms` at P95 (`~2.1%` duty cycle at `0.7 Hz` ingest, zero throughput drop). Follow-up: benchmark half-resolution (`160×120`) DIS optical flow inside `utils/cred_dynamic.py` to bring live-SLAM P95 safely under `12–15 ms`.
  2. **Per-keyframe `C_i` CSV logging**: Extend `--cred_d2_log_csv` writer in `train_slam.py` / `SlamCredibilityAdapter` to append per-keyframe `(uid, C_i, dyn_ratio, dt_ms, lat_ms)` rows in addition to the run-level summary JSON.
  3. **Pending `G15` datasets**: Self-collected unknown-category Track B sequences and mounted `/media/zcyf/新加卷` (or regenerated `Dynamic01.bag` / `Dynamic02.bag`) remain required before `G15` can promote `[CRED-D2, experimental]` flags to `adopted`.
