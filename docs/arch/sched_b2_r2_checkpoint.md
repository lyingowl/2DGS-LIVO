# Architect Checkpoint — SCHED-B2-R2

- **Task / Experiment ID**: `SCHED-B2-R2` (Phase 2 GPU Integration Round 1 Follow-Up, `G14` / Module B)
- **Landing Note**: [sched_b2_r2_landing.md](sched_b2_r2_landing.md)
- **Pre-registration**: [sched_b2_r2_prereg.md](../graduation/sched_b2_r2_prereg.md)
- **Report**: [sched_b2_r2_report.md](../graduation/sched_b2_r2_report.md)
- **Verdict**: **`ok`** (`train_slam.py` `7343 -> 7345 <= 7359` `+2` lines strictly for 1 `[SCHED-B2-R2, experimental]` default-OFF flag; `training()` unchanged at `3100 <= 3109`; `scene/__init__.py` `0` delta at `2201`; AST max fn lengths `<= 85 <= 150`; `test_sched_b1.py` `7/7` & `sched_b2_test.py` `6/6` PASS; frozen `A6` untouched)

---

## 1. Code-Health Metrics Diff (`python3 research/tools/code_metrics.py`)

```text
train_slam.py                      lines=  7345 flags= 242 longest=[(3100, 'training'), (372, 'training_report')]
ros_bridge.py                      lines=  1319 flags=   0 longest=[(264, '_pc_callback_impl'), (168, '_sync_callback_impl')]
replay_bridge.py                   lines=   967 flags=   0 longest=[(156, '_load'), (118, '_load')]
scene/__init__.py                  lines=  2201 flags=   0 longest=[(404, '_ingest_loop_impl'), (143, '__init__')]
scene/gaussian_model.py            lines=  1285 flags=   0 longest=[(169, '_merge_close_points_impl'), (102, 'extend_xyz')]
gaussian_renderer/__init__.py      lines=   286 flags=   0 longest=[(199, 'render'), (17, '_get_or_realloc_buffer')]
scripts/ {'entries': 386, 'tests': 92, 'runners': 19} utils modules 47
```

| File / Metric | Pre-R2 (`SCHED-B2` close) | Close Checkpoint | Delta | Budget Rule Status |
| --- | --- | --- | ---: | --- |
| `train_slam.py` lines / longest fn / flags | `7343` / `3100` / `241` | `7345` / `3100` / `242` | `+2` / `0` / `+1` | PASS (`<= 7359` cap, `training()` `-9` vs `3109`) |
| `scene/__init__.py` lines | `2201` | `2201` | `0` | PASS (`0` edits) |
| `ros_bridge.py` / `replay_bridge.py` / `gaussian_model.py` | `1319` / `967` / `1285` | `1319` / `967` / `1285` | `0` | PASS |
| `output/stage_sota/gs_a6/source/repo` | frozen TB-1 | untouched | `0` | PASS |
| `utils/sched_budget.py` AST max fn | `82` | `85` (`_offer_locked`) | `+3` | PASS (`<= 150`) |
| `utils/sched_slam_adapter.py` AST max fn | `67` | `69` (`stats`) | `+2` | PASS (`<= 150`) |
| `utils/gpu_laptop_emu.py` AST max fn | `61` | `61` (`acquire`) | `0` | PASS (`<= 150`) |

## 2. New CLI Flag & Lifecycle

- `--sched_b2_anchor_slots` `[SCHED-B2-R2, experimental]` (`type=int, default=0`, `train_slam.py:7007`): keeps `anchor_slots=0` default OFF bit-identical to `SCHED-B2`; remains `experimental` while `G14` stays open.

## 3. Dead / Duplicated Code Audit & Errata Closure

- `_offer_dual_subpool_locked` cleanly reuses `_nearest_neighbor_distances`, `_sort_key`, and `_sync_union_locked` in `utils/sched_budget.py` without duplicating `RepresentativeReplayPool` or modifying `scene/__init__.py`.
- `REV-SCHED-B2` Errata E1 (`torch_cuda_peaks_mib` persisted directly in `gpu_telemetry_summary.json` & `sched_b2_eval_summary.json`) and E3 (`replays_after_leave_selected` & `replay_updates_effective_total`) are resolved in code. Note that `r4/resource_peaks.json` stayed empty (`events_sampled=0`) because `r4/events.jsonl` does not emit `torch_alloc_mb` keys; `gpu_laptop_emu.py` provides the authoritative end-of-process CUDA allocator peaks.

```text
Architect checkpoint — SCHED-B2-R2 — 2026-11-26
metrics: train_slam lines 7343->7345 (baseline 7339, cap 7359), longest fn 3100->3100 (baseline 3109), flags 241->242 (+1), scripts 386->386
new flags: --sched_b2_anchor_slots [SCHED-B2-R2, experimental]
dead/duplicated code found: none
verdict: ok
```
