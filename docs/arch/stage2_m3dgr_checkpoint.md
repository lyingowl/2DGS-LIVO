# Architect Close Checkpoint — STAGE2-M3DGR

- **Task / Experiment ID**: `STAGE2-M3DGR` (Phase B — Live ROS M3DGR `Dynamic02` + `Occlusion01` Validation of Frozen Freeze Gate F1 `B / D / G`)
- **Date (UTC)**: 2026-11-28
- **Landing Note**: [stage2_m3dgr_landing.md](stage2_m3dgr_landing.md)
- **Pre-registration**: [stage2_m3dgr_prereg.md](../graduation/stage2_m3dgr_prereg.md)
- **Report**: [stage2_m3dgr_report.md](../graduation/stage2_m3dgr_report.md)
- **Dossier**: [STAGE2-M3DGR/meta.md](../../research/experiments/closed/STAGE2-M3DGR/meta.md) *(active until `DEC-057` closure)*
- **Verdict**: **`ok`** (`0` edits to core SLAM entrypoints `train_slam.py`, `ros_bridge.py`, `replay_bridge.py`, `scene/__init__.py`, `scene/gaussian_model.py`, `gaussian_renderer/__init__.py`, `0` new CLI flags, `0` changes to frozen `DEC-056` B/D/G modules or TB-1 reference; audited 33-line `utils/source_identity.py` schema backport has **`0` diff** vs `dyn_v1`; all new harness functions `<= 139 <= 150` lines; `scripts/stage2_m3dgr_test.py` `4/4` PASS).

---

## 1. Code-Health Metrics Diff (`python3 research/tools/code_metrics.py`)

Directly verified at Phase B close (`2026-11-28`):

```text
train_slam.py                      lines=  7474 flags= 256 longest=[(3072, 'training'), (372, 'training_report')]
ros_bridge.py                      lines=  1325 flags=   0 longest=[(264, '_pc_callback_impl'), (171, '_sync_callback_impl')]
replay_bridge.py                   lines=   967 flags=   0 longest=[(156, '_load'), (118, '_load')]
scene/__init__.py                  lines=  2210 flags=   0 longest=[(412, '_ingest_loop_impl'), (144, '__init__')]
scene/gaussian_model.py            lines=  1515 flags=   0 longest=[(158, '_merge_close_points_impl'), (118, 'extend_xyz')]
gaussian_renderer/__init__.py      lines=   286 flags=   0 longest=[(199, 'render'), (17, '_get_or_realloc_buffer')]
scripts/ {'entries': 388, 'tests': 92, 'runners': 19} utils modules 47
```

| File / Metric | Landing Baseline (`DEC-056`) | Close Checkpoint (`STAGE2-M3DGR`) | Delta | Budget / Invariant | Status |
| --- | ---: | ---: | ---: | --- | --- |
| `train_slam.py` lines / `training()` / flags | `7474` / `3072` / `256` | **`7474` / `3072` / `256`** | **`0` / `0` / `0`** | Frozen Freeze Gate F1 contract | **PASS** |
| `ros_bridge.py` / `replay_bridge.py` | `1325` / `967` | **`1325` / `967`** | **`0` / `0`** | Zero core SLAM edits | **PASS** |
| `scene/__init__.py` / `scene/gaussian_model.py` | `2210` / `1515` (`_merge=158`) | **`2210` / `1515` (`158`)** | **`0` / `0`** | Zero core SLAM edits | **PASS** |
| `gaussian_renderer/__init__.py` | `286` | **`286`** | **`0`** | Zero core SLAM edits | **PASS** |
| `utils/` module count (`B/D/G/emu` adapters) | `47` | **`47`** | **`0`** | Frozen B/D/G adapters (`0` diff); audited `utils/source_identity.py` backport (`+36/-3`) | **PASS** |
| `scripts/` entries | `386` | **`388`** | `+2` | `<id>_*` compliant (`scripts/stage2_m3dgr/` + `scripts/stage2_m3dgr_test.py`) | **PASS** |
| Frozen repos (`gs_a6/source/repo`, `oxford_spires/integration/source/repo`, `sched_b2/`) | Frozen | Frozen | **`0`** | TB-1 / prior-round immutability | **PASS** |

---

## 2. Audited Code & Harness Delta

1. **`utils/source_identity.py` (`+36 / -3`, net `+33` lines; `diff -u` vs `output/stage_sota/dyn_v1/source/repo/utils/source_identity.py` = `0` bytes)**:
   - Backported `CROSS_SCHEMA = 'cross-c1-identity-split-v1'` and `SourceSplitIndex._resolve_cross_sequence(self, provenance)` verbatim from the archived `dyn_v1` repository after `d02_b0_attempt1_schema_fail` surfaced that local M3DGR `D02` and `OCC01` `identity_split.json` manifests use `cross-c1-identity-split-v1`.
   - Preserves fail-closed `tmr-v2-identity-split-v1` validation untouched; pinned by `test_source_identity_cross_and_tmr_v2` in [scripts/stage2_m3dgr_test.py](../../scripts/stage2_m3dgr_test.py).
2. **`scripts/stage2_m3dgr/run_stage2_m3dgr_arm.py` (AST `max_fn_len = 132 <= 150`, `run_live`)**:
   - `_wait_file(path, proc, timeout_sec=120.0)` (`L349-357`): eliminates the `release_plan.json` startup race diagnosed in `d02_b3a_attempt1_release_plan_race` by polling for non-empty `release_plan.json` while checking publisher liveness.
   - `_prewarm_and_exec_train_slam(slam_args)` (`L513-533`): resolves the `4.12–4.26 s` cold CUDA context / `simple_knn` startup preflight timeout diagnosed in `d02_b0_attempt2_cold_cuda_4p26s` and `d02_b3a_attempt2_cold_cuda_4p12s` entirely inside the harness (zero edits to `train_slam.py`), warming `distCUDA2` + `torch.cross` inside the `6144 MiB` capped process before ROS subscribe, then calling `torch.cuda.empty_cache()` and **`torch.cuda.reset_peak_memory_stats()`** so recorded VRAM peaks strictly reflect `train_slam.py`.
3. **`scripts/stage2_m3dgr/eval_stage2_m3dgr.py` (AST `max_fn_len = 139 <= 150`, `_eval_fixed40_and_forgetting`)**:
   - Evaluates DEC-014 `fixed40` PSNR/SSIM/LPIPS, `D02` 5-px dilated `outside_box_psnr` / `strict_bg_ssim` / `inside_box_psnr`, `identity_split.json` leak audit (`0` leaks on 8/8 arms), online $\Delta_{\mathrm{forget}}$ (`0` missing bag frames), and `cred_d2_log.csv` + GPU telemetry hard-stop verdicts.
4. **`scripts/stage2_m3dgr_test.py` (AST `max_fn_len = 61 <= 150`)**:
   - Verified directly via `CUDA_VISIBLE_DEVICES="" python3 scripts/stage2_m3dgr_test.py`: **`4/4` PASS** (`test_dry_run_all_8_arms_and_flags`, `test_eval_cpu_helpers`, `test_source_identity_cross_and_tmr_v2`, `test_code_health_ast_and_zero_media_refs`).

---

## 3. CLI Flag Lifecycle & Technical Debt

- **New CLI flags added**: **`None`** (`256 -> 256`; all Freeze Gate F1 experimental flags consumed unmodified).
- **Dead / duplicated code found**: None introduced.
- **Open architectural follow-ups (deferred beyond Freeze Gate F1)**:
  1. **Module D optical-flow reference cadence vs `0.7 Hz` keyframe acceptance (`Condition C2`)**: Because `CameraProvider` accepts keyframes at `train_accept_min_interval_sec = 1.4286 s`, `dt_prev_ms` clamped to `500 ms` on all M3DGR keyframes (`q_mean = 0.1259 / 0.0767`). Feeding consecutive ~`5–10 Hz` frames into `SlamCredibilityAdapter` (while keeping `0.7 Hz` training acceptance) should be evaluated in a future dedicated step card before multi-seed `G4`/`G15`/`G17` scaling.
  2. **Multi-seed (`G4`/`G8`/`G17`) & Track B unseen categories (`G15`)**: Still pending Phase C capture/evaluation (`docs/graduation/track_b_capture_protocol.md`).
