# Architect Landing Note — CRED-D3

- **Task / Experiment ID**: `CRED-D3` (Phase A Freeze Gate F1 — Live-SLAM `P95 <= 20.0 ms` & Static NVS Recovery, mapped to [goal_tree.md](../../research/goal_tree.md) row `G15` / Module D, Priority #2)
- **Date (UTC)**: 2026-11-27
- **Resource Class**: Pure-CPU optical-flow backend upgrade & D02 sweep (`0` GPU) → User-approved Phase A Oxford `360 s` Laptop-emulated GPU verification (`bd_d3`, `bdg_d3`)
- **Pre-registration**: [cred_d3_prereg.md](../graduation/cred_d3_prereg.md)
- **Dossier**: [CRED-D3/meta.md](../../research/experiments/closed/CRED-D3/meta.md)
- **Closed Predecessor**: [cred_d2_checkpoint.md](cred_d2_checkpoint.md) · [cred_d2_report.md](../graduation/cred_d2_report.md) · [cred_d2_review.md](../graduation/cred_d2_review.md) (`ACCEPT WITH ERRATA` `D-E1..D-E4`)
- **Governance Gate (`protocol.md` §2a)**: **User-authorized under Option 1 (`/swarm`) Phase A**. `CRED-D3` modifies only `utils/cred_dynamic.py`, `utils/cred_slam_adapter.py`, `scripts/cred_d2_test.py`, and (via `@sched-b2`) a 2-line minimal update in `train_slam.py` (`0` edits to `ros_bridge.py`, `scene/__init__.py`, `scene/gaussian_model.py`, or frozen reference `output/stage_sota/gs_a6/source/repo`).

---

## 1. Baseline Code-Health Metrics (Post-`CRED-D2`/`DENS-G2`, `python3 research/tools/code_metrics.py`)

```text
train_slam.py                      lines=  7503 flags= 254 longest=[(3072, 'training'), (372, 'training_report')]
ros_bridge.py                      lines=  1325 flags=   0 longest=[(264, '_pc_callback_impl'), (171, '_sync_callback_impl')]
replay_bridge.py                   lines=   967 flags=   0 longest=[(156, '_load'), (118, '_load')]
scene/__init__.py                  lines=  2210 flags=   0 longest=[(412, '_ingest_loop_impl'), (144, '__init__')]
scene/gaussian_model.py            lines=  1515 flags=   0 longest=[(158, '_merge_close_points_impl'), (118, 'extend_xyz')]
gaussian_renderer/__init__.py      lines=   286 flags=   0 longest=[(199, 'render'), (17, '_get_or_realloc_buffer')]
```

---

## 2. Landing Locations & Interface Contract (`REV-CRED-D2` Errata Closure)

| Component | Target Path | Design & Budget Contract ([code_health.md](../../research/code_health.md)) |
| --- | --- | --- |
| Core CPU library | [cred_dynamic.py](../../utils/cred_dynamic.py) | Add `flow_backend: str = "farneback"` (`"farneback"`, `"dis_ultrafast"`, `"dis_fast"`) and `flow_scale: float = 1.0` to `CredibilityConfig` (all existing defaults unchanged -> `scripts/cred_d1_test.py` `7/7` bit-exact). Cache per-thread `cv2.DISOpticalFlow_create(...)` via `threading.local()` (zero lock contention, thread-safe); when `flow_scale < 1.0`, downsample `gc, gp` with `cv2.INTER_AREA`, compute DIS flow, upsample with `cv2.INTER_LINEAR`, and scale vectors by `(w / sw, h / sh)`. Every function `<= 150` lines; `0` `torch`/CUDA/ROS imports. |
| SLAM adapter | [cred_slam_adapter.py](../../utils/cred_slam_adapter.py) | Add `"fast_dis"` to `CRED_D2_MODES` (`("off", "fast_preset", "fast_dis", "full", "adaptive_cov_only")`), mapping `"fast_dis"` to the D02 sweep winner **`flow_backend="dis_ultrafast", flow_scale=0.5`** (`160×120` DIS-Ultrafast: `7.69 ms` P95 CPU, `0.7906` sparse AUROC). Add `CRED_LOG_CSV_FIELDS`, `get_frame_logs()`, and `write_log_csv(csv_path)` writing **per-keyframe rows** (`frame_uid, dt_prev_ms, dtheta_rad, trans_m, frame_cred_c, dyn_ratio, unc_ratio, q_mean, total_ms, flow_ms`) while preserving `cred_d2_summary.json` (closes `REV-CRED-D2` erratum `D-E3`). Every function `<= 150` lines; `0` `torch`/CUDA/ROS imports. |
| CPU verification gate | [cred_d2_test.py](../../scripts/cred_d2_test.py) | Extend existing `6/6` suite with `test_fast_dis_d02_latency_auroc_and_per_frame_csv` enforcing pinned 1-thread D02 **`P95 <= 10.0 ms`**, **`AUROC >= 0.71`**, **`Rec@FPR5 >= 0.25`**, exact 10-column per-frame CSV output (`84` rows), `mode='off'` zero-file passthrough, and AST `max_fn_len <= 150` across both `cred_dynamic.py` and `cred_slam_adapter.py`. |
| `train_slam.py` *(minimal `@sched-b2` wire)* | `L850-885` (`_flush_cred_d2_outputs`), `L7420` (`--cred_d2_mode`) | **(1)** Add `'fast_dis'` to `--cred_d2_mode` `choices` (`0` new CLI flags, `0` net lines); **(2)** replace the 22-line inline 1-row summary CSV writer in `_flush_cred_d2_outputs` (`L863-884`) with a 1-line `cred_adapter.write_log_csv(csv_path)` call (**net `-20` lines in `train_slam.py`**, **`0` lines added to `training()`**). |
| `ros_bridge.py` & `scene/__init__.py` | Untouched (`0` lines changed) | Existing `CRED-D2` hooks (`+6` / `+9` lines) are backend-agnostic and work directly with `--cred_d2_mode fast_dis` and updated `--cred_d2_soft_floor`. |
| Frozen reference | `output/stage_sota/gs_a6/source/repo` | Untouched (`0` changes per TB-1 invariant). |

---

## 3. CLI Flag Lifecycle (`0` New Flags Added)

- **New CLI flags added in `CRED-D3`**: **`None`** (`flags` delta = `0`).
- **Updated choice value**: `--cred_d2_mode` extends `choices` from `['off', 'fast_preset', 'full', 'adaptive_cov_only']` to `['off', 'fast_preset', 'fast_dis', 'full', 'adaptive_cov_only']`, keeping `default='off'` and `[CRED-D2, experimental]` intact.
- **Static-scene floor parameter**: Reuses existing `--cred_d2_soft_floor` (`default=0.05` preserved for backward compatibility; `CRED-D3` Oxford Phase A runs pass `--cred_d2_soft_floor 0.25` to test static `in23` NVS non-regression).
