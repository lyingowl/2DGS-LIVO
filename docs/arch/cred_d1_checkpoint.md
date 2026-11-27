# Architect Checkpoint — CRED-D1

- **Task / Experiment ID**: `CRED-D1` (Phase 2 Round 2, `G15` / Module D standalone implementation & 5-arm frozen D02 CPU benchmark)
- **Landing Note**: [cred_d1_landing.md](cred_d1_landing.md)
- **Pre-registration**: [cred_d1_prereg.md](../graduation/cred_d1_prereg.md)
- **Report**: [cred_d1_report.md](../graduation/cred_d1_report.md)
- **Verdict**: **`ok`** (zero core SLAM edits; `train_slam.py` net growth `0`; AST max function length in `utils/cred_dynamic.py` = `105` lines `<= 150`; `0` new CLI flags; script named strictly `scripts/cred_d1_test.py`)

---

## 1. Code-Health Metrics Diff (`python3 research/tools/code_metrics.py`)

```text
train_slam.py                      lines=  7339 flags= 241 longest=[(3109, 'training'), (372, 'training_report')]
ros_bridge.py                      lines=  1319 flags=   0 longest=[(264, '_pc_callback_impl'), (168, '_sync_callback_impl')]
replay_bridge.py                   lines=   967 flags=   0 longest=[(156, '_load'), (118, '_load')]
scene/__init__.py                  lines=  2201 flags=   0 longest=[(404, '_ingest_loop_impl'), (143, '__init__')]
scene/gaussian_model.py            lines=  1285 flags=   0 longest=[(169, '_merge_close_points_impl'), (102, 'extend_xyz')]
gaussian_renderer/__init__.py      lines=   286 flags=   0 longest=[(199, 'render'), (17, '_get_or_realloc_buffer')]
scripts/ {'entries': 381, 'tests': 92, 'runners': 19} utils modules 42
```

| File / Metric | Landing Baseline (`2026-11-24`) | Close Checkpoint | Delta | Budget Rule Status |
| --- | --- | --- | ---: | --- |
| `train_slam.py` lines / longest fn / flags | `7339` / `3109` / `241` | `7339` / `3109` / `241` | `0` / `0` / `0` | PASS (0 net growth) |
| `ros_bridge.py` lines | `1319` | `1319` | `0` | PASS |
| `replay_bridge.py` lines | `967` | `967` | `0` | PASS |
| `scene/__init__.py` lines | `2201` | `2201` | `0` | PASS |
| `scene/gaussian_model.py` lines | `1285` | `1285` | `0` | PASS |
| `gaussian_renderer/__init__.py` lines | `286` | `286` | `0` | PASS |
| `output/stage_sota/gs_a6/source/repo` | frozen TB-1 | untouched | `0` | PASS |
| `utils/*.py` modules | `41` | `42` (`+utils/cred_dynamic.py`) | `+1` | Longest fn = `105` lines (`<= 150`) |
| `scripts/` entries | `380` | `381` (`+scripts/cred_d1_test.py`) | `+1` | `<id>_*` rule compliant |

## 2. New CLI Flags & Lifecycle

- **New CLI flags**: `None` (`flags = 241 -> 241`).

## 3. Dead / Duplicated Code Audit & Design Notes

- [utils/cred_dynamic.py](../../utils/cred_dynamic.py) consolidates Voronoi depth densification, analytic ego-flow / $J_d$ projection, SE(3) inverse (`_se3_inv`), adaptive covariance, multimodal fusion, and `RLock`-guarded causal log-odds accumulation into one cohesive pure-CPU module (`max_fn_len = 105`), avoiding duplicate `w2c` matrix inversions between flow projection and relative-rotation telemetry.
- Operational note for `CRED-D2` wiring: pin single-thread OpenBLAS/OpenCV (`cv2.setNumThreads(1)`) for the `320×240` credibility worker so `16`-thread fork overhead does not push P95 latency from `15.44 ms` above `20.0 ms`.

## 4. `REV-CRED-D1` Errata & Pre-Wiring Action Items (`CRED-D2`)

All 3 non-blocking errata from independent audit [cred_d1_review.md](../graduation/cred_d1_review.md) (`0b046073-3858-44d3-8254-8ebb1d137a3b`, `ACCEPT WITH ERRATA`) are closed or gated prior to `CRED-D2`:
1. **`temporal_tau_ms = 1500.0 ms` decay disclosure**: Documented `decay = temporal_decay ** max(1.0, dt_kf_ms / temporal_tau_ms)` (`[0.345, 0.650]` across `1.462–3.701 s` D02 gaps) in `cred_d1_prereg.md` §3 & `cred_d1_report.md` §1.
2. **Tolerance, timing-note & `+1` pixel attribution**: Clarified `<= 1e-4` prereg vs `< 2e-4` runtime assert (actual `<= 1.71e-5` passes both), removed unlogged `22.95 ms` inline baseline phrase from `cred_d1_report.md` §4, corrected `+1` dense pixel attribution (`float32` vs `float64` ego-flow FoV boundary rounding), `-36.44%` precision, and `dt >= 70 ms` label (`uid=246` `70.759 ms`).
3. **`CRED-D2` thread-safety & test-coverage items**: Move `self.temporal._prev_w2c` lookup (`utils/cred_dynamic.py:545`) and `self._cache` access under `RLock` (or confine `DynamicCredibilityEstimator` to a single thread) and add explicit unit tests for `apply_optional_semantic_prior` + non-identity temporal warp prior prior to `CRED-D2` wiring.
