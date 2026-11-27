# Architect Landing Note — SCHED-B2-R2

- **Task / Experiment ID**: `SCHED-B2-R2` (Phase 2 GPU Integration Round 1 Follow-Up Ablation, mapped to [goal_tree.md](../../research/goal_tree.md) row `G14` / Module B)
- **Date (UTC)**: 2026-11-26
- **Resource Class**: CPU parity & unit-test pre-gate (`<= 5 min`) → User-authorized paired GPU Stage 1 follow-up (`<= 25 min`, RTX 3060 `100.0 W / 1455 MHz` + `6144 MiB` cap)
- **Pre-registration**: [sched_b2_r2_prereg.md](../graduation/sched_b2_r2_prereg.md)
- **Governance**: User explicitly selected Option 1 (`"选择1"`), authorizing `SCHED-B2-R2` 1-factor ablation on top of `SCHED-B2` ([sched_b2_landing.md](sched_b2_landing.md), [sched_b2_checkpoint.md](sched_b2_checkpoint.md)).

---

## 1. Baseline Code-Health Metrics (`python3 research/tools/code_metrics.py`)

```text
train_slam.py                      lines=  7343 flags= 241 longest=[(3100, 'training'), (372, 'training_report')]
ros_bridge.py                      lines=  1319 flags=   0 longest=[(264, '_pc_callback_impl'), (168, '_sync_callback_impl')]
replay_bridge.py                   lines=   967 flags=   0 longest=[(156, '_load'), (118, '_load')]
scene/__init__.py                  lines=  2201 flags=   0 longest=[(404, '_ingest_loop_impl'), (143, '__init__')]
scene/gaussian_model.py            lines=  1285 flags=   0 longest=[(169, '_merge_close_points_impl'), (102, 'extend_xyz')]
gaussian_renderer/__init__.py      lines=   286 flags=   0 longest=[(199, 'render'), (17, '_get_or_realloc_buffer')]
scripts/ {'entries': 386, 'tests': 92, 'runners': 19} utils modules 47
```

---

## 2. Planned Landing Places & Interface Contract

| Component | Target Path | Design & Budget Contract (`code_health.md`) |
| --- | --- | --- |
| Standalone pool logic | [utils/sched_budget.py](../../utils/sched_budget.py) | Add `anchor_slots: int = 0` (`0 <= anchor_slots < capacity`) to `ForgettingAwareReplayPool.__init__` and extract `_offer_dual_subpool_locked(...)`; when `anchor_slots == 0`, keep 100% bit-exact `legacy_b5` / `forgetting_aware` behavior. When `anchor_slots > 0`, partition `capacity` into protected spatial anchors (`legacy_b5` `nn` rule, immune to saturation eviction) and `capacity - anchor_slots` rotating anti-starvation slots (unconditional admission of anchor-rejected frames, evict highest `replay_count` tie-broken by oldest `source_time` / smallest `uid`), keeping `self._members` unified for `compute_priority_distribution` sampling. All functions `<= 150` lines. |
| Adapter wiring | [utils/sched_slam_adapter.py](../../utils/sched_slam_adapter.py) | Forward `sched_b2_anchor_slots` into `ForgettingAwareReplayPool(..., anchor_slots=...)`; expose `anchor_slots` and explicit `replay_updates_effective_total` alongside `replay_updates_total` in `stats()` (addressing `REV-SCHED-B2` Erratum E3). All functions `<= 150` lines. |
| Core entry CLI | [train_slam.py](../../train_slam.py) | Add 1 default-OFF CLI flag `--sched_b2_anchor_slots` (`type=int, default=0`, `[SCHED-B2-R2, experimental]`) at `L7006` (`+2` lines -> `<= 7345` total, well within `<= 7359` `SCHED-B2` CLI waiver; `training()` strictly `3100 <= 3109` with `0` edits; `scene/__init__.py` `0` delta). |
| GPU telemetry E1 fix | [utils/gpu_laptop_emu.py](../../utils/gpu_laptop_emu.py) | Persist `torch_cuda_peaks_mib` (`max_allocated_mib`, `max_reserved_mib`) in `gpu_telemetry_summary.json` inside `--run-script` `finally:` block (addressing `REV-SCHED-B2` Erratum E1); all functions `<= 150` lines. |
| Workcopy & runners | `cross_dataset/oxford_spires/sched_b2/*` | Mirror `--sched_b2_anchor_slots` in `build_sched_b2_workcopy.py`, add `--arm b2a` / `--arm b2b` in `prepare_sched_b2.py` & `train_sched_b2.sh`, and extract `r4/resource_peaks.json` + label `replays_after_leave_selected` in `eval_sched_b2.py` (E1 & E3 closure). |
| Pre-GPU parity tests | [scripts/sched_b2_test.py](../../scripts/sched_b2_test.py) | Add unit tests for `anchor_slots=0` parity, `anchor_slots=24` anchor protection + `< 5%` zero-replay rate, and `--sched_b2_anchor_slots` CLI / adapter stats. |
| Frozen reference | `output/stage_sota/gs_a6/source/repo` | Untouched (`0` changes per TB-1 invariant). |

---

## 3. New CLI Flag Lifecycle (`[SCHED-B2-R2, experimental]`, Default OFF)

- `--sched_b2_anchor_slots` (`type=int`, `default=0`, `help='[SCHED-B2-R2, experimental] Protected spatial anchor slots inside replay capacity (0=off).'`)
