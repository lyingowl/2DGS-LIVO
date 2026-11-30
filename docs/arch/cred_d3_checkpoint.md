# Architect Close Checkpoint — CRED-D3

- **Task / Experiment ID**: `CRED-D3` (Phase A Freeze Gate F1, [goal_tree.md](../../research/goal_tree.md) row `G15` / Module D, Priority #2)
- **Date (UTC)**: 2026-11-27
- **Landing Note**: [cred_d3_landing.md](cred_d3_landing.md)
- **Pre-registration**: [cred_d3_prereg.md](../graduation/cred_d3_prereg.md)
- **Report**: [cred_d3_report.md](../graduation/cred_d3_report.md)
- **Dossier**: [CRED-D3/meta.md](../../research/experiments/closed/CRED-D3/meta.md)
- **Predecessor Checkpoint**: [cred_d2_checkpoint.md](cred_d2_checkpoint.md)
- **Reviewer Sign-Off**: Pending independent `REV-CRED-D3` audit (`docs/graduation/cred_d3_review.md`)
- **Verdict**: **`ok`** — `train_slam.py` **shrunk net `-29` lines (`7503 -> 7474`)** across Phase A (`-21` lines from replacing the inline `_flush_cred_d2_outputs` CSV writer with `cred_adapter.write_log_csv(csv_path)`), **`training()` delta = `0` (`3072 -> 3072`)**, **`0` new `CRED-D3` CLI flags**, **`0` edits to `ros_bridge.py` / `scene/__init__.py` / `scene/gaussian_model.py` / frozen TB-1 repo**, and every function in `utils/cred_dynamic.py` (`max_fn = 104`) and `utils/cred_slam_adapter.py` (`max_fn = 123`) stays strictly `<= 150` lines with `0` `torch`/CUDA/ROS imports.

---

## 1. Code-Health Metrics Diff (`python3 research/tools/code_metrics.py`)

```text
train_slam.py                      lines=  7474 flags= 256 longest=[(3072, 'training'), (372, 'training_report')]
ros_bridge.py                      lines=  1325 flags=   0 longest=[(264, '_pc_callback_impl'), (171, '_sync_callback_impl')]
replay_bridge.py                   lines=   967 flags=   0 longest=[(156, '_load'), (118, '_load')]
scene/__init__.py                  lines=  2210 flags=   0 longest=[(412, '_ingest_loop_impl'), (144, '__init__')]
scene/gaussian_model.py            lines=  1515 flags=   0 longest=[(158, '_merge_close_points_impl'), (118, 'extend_xyz')]
gaussian_renderer/__init__.py      lines=   286 flags=   0 longest=[(199, 'render'), (17, '_get_or_realloc_buffer')]
scripts/ {'entries': 386, 'tests': 92, 'runners': 19} utils modules 47
```

| File / Metric | Pre-Phase-A (`cred_d2_checkpoint`) | Post-Phase-A (`CRED-D3` + `DENS-G3`) | Delta (`CRED-D3` / joint) | Budget / Invariant | Status |
| --- | ---: | ---: | --- | --- | --- |
| `train_slam.py` lines | `7503` | **`7474`** | **`-21` (`_flush_cred_d2_outputs`) / `-29` total** | Target direction `↓` (net shrinkage) | **PASS** |
| `train_slam.py` longest fn `training()` | `3072` | **`3072`** | **`0`** (`-37` vs HEAD `3109`) | `<= 3109` (`0` growth) | **PASS** |
| `train_slam.py` CLI flags | `254` | `256` | **`0` `CRED-D3`** (`+2` `[DENS-G3, experimental]`) | `0` new `CRED-D3` flags (`fast_dis` added to `--cred_d2_mode` choices) | **PASS** |
| `ros_bridge.py` lines | `1325` | `1325` | **`0`** | `0` delta | **PASS** |
| `scene/__init__.py` lines | `2210` | `2210` | **`0`** | `0` delta | **PASS** |
| `scene/gaussian_model.py` lines | `1515` | `1515` | **`0`** | `0` delta | **PASS** |
| `replay_bridge.py` / `gaussian_renderer/__init__.py` | `967` / `286` | `967` / `286` | `0` / `0` | `0` delta | **PASS** |
| `output/stage_sota/gs_a6/source/repo` | Frozen TB-1 | Frozen TB-1 | `0` | `0` changes (TB-1 invariant) | **PASS** |
| `utils/cred_dynamic.py` max fn len | `106` | **`104`** | `-2` (`flow_backend` + `flow_scale` + `_compute_optical_flow`) | `<= 150` lines/fn, `0` `torch`/CUDA/ROS imports | **PASS** |
| `utils/cred_slam_adapter.py` max fn len | `112` | **`123`** | `+11` (`fast_dis` + per-frame `write_log_csv`) | `<= 150` lines/fn, `0` `torch`/CUDA/ROS imports | **PASS** |
| `scripts/cred_d2_test.py` | `6/6` PASS | **`7/7` PASS** | `+1` (`fast_dis` `P95<=10ms`, `AUROC>=0.71`, `Rec@FPR5>=0.25`, `84` CSV rows) | `<id>_*` naming compliant | **PASS** |

---

## 2. CLI Flag Lifecycle (`CRED-D3` Delta = `0` New Flags)

- **New flags added by `CRED-D3`**: **`None`**.
- **Updated choice value**: `--cred_d2_mode` now accepts `'fast_dis'` alongside `['off', 'fast_preset', 'full', 'adaptive_cov_only']` (`default='off'`, `[CRED-D2, experimental]`).
- **Status of all 6 `[CRED-D2, experimental]` flags**: Remain `experimental` (default OFF) until Track B unseen-category evaluation and Stage 2 M3DGR D01/D02 dynamic anti-ghosting close `G15`.

---

## 3. Errata Closure Ledger (`REV-CRED-D2` -> `CRED-D3`) & Open Technical Debt

| `REV-CRED-D2` Erratum | Status in `CRED-D3` | Verified Evidence |
| --- | --- | --- |
| **`D-E1`** (live-SLAM `P95` `29.42/32.87 ms > 20 ms`) | **CLOSED** | `bd_r2 P95 = 16.15 ms`, `bdg_r2 P95 = 17.41 ms` (`<= 20.0 ms`, `0` hard stops/waivers; idle D02 `7.69 ms` sweep / `7.64–9.57 ms` test) |
| **`D-E2`** (`bd` Oxford `in23` `-0.212 dB > -0.10 dB`) | **CLOSED** | `bd_r2` beats `B3a` on ALL NVS splits (`in23 14.583 > 14.566`, `out105 12.593 > 12.566`, `all128 12.950 > 12.925`, `16.80 iter/s +7.0%`, TLS `F1@0.10 = 0.4701`) |
| **`D-E3`** (1-row `cred_d2_log.csv` + `0/0` odom under replay) | **PARTIALLY CLOSED** (`CSV` closed; live ATS `odom` awaits ROS bag) | `cred_d2_log.csv` now writes **`248` per-keyframe 10-column rows** (`bd_r2`, `bdg_r2`) while preserving `cred_d2_summary.json`; real ROS ATS `odom_desawtooth > 0` remains `not_measured` until live ROS / derived D01/D02 bag replay |
| **`D-E4`** (Track B unseen categories & D01 dynamic `not_measured`) | **OPEN (`G15`)** | Truthfully preserved as `not_measured` until datasets are captured/mounted |

- **Dead / duplicated code found**: Removed 21 lines of inline CSV serialization in `train_slam.py:_flush_cred_d2_outputs`, delegating cleanly to `SlamCredibilityAdapter.write_log_csv(csv_path)`.
- **Open Phase B architecture item (diagnosed by per-keyframe CSV)**: Under `0.7 Hz` (`1,428.6 ms`) keyframe admission, `SlamCredibilityAdapter` compares consecutive *admitted* keyframes (`dt_prev_ms` clamped to `500.0 ms`), depressing wide-baseline Oxford static `q_mean` to `~0.445`. Caching the immediately preceding raw RGB frame + pose (`dt ≈ 33–50 ms`) before rate-limit decimation is the clean Phase B fix to align online static `q_mean` (`~0.84`) with `dens_g2_tau_static_densify = 0.55`.
