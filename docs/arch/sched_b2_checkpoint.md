# Architect Close Checkpoint — SCHED-B2

- **Task / Experiment ID**: `SCHED-B2` (Phase 2 GPU Integration Round 1, [goal_tree.md](../../research/goal_tree.md) row `G14` / Module B)
- **Date (UTC)**: 2026-11-26
- **Landing Note**: [sched_b2_landing.md](sched_b2_landing.md)
- **Pilot Report**: [sched_b2_report.md](../graduation/sched_b2_report.md)
- **Reviewer Sign-Off**: Pending independent `REV-SCHED-B2` audit (`docs/graduation/sched_b2_review.md`)

---

## 1. Code-Health Metrics Delta (`python3 research/tools/code_metrics.py`)

| File / Metric | Landing Note HEAD Baseline | Pre-Edit Working-Tree Baseline | Post-SCHED-B2 | Delta (vs WT / vs HEAD) | Budget / Invariant | Status |
| --- | ---: | ---: | ---: | --- | --- | --- |
| `train_slam.py` lines | `7339` | `7326` | **`7343`** | `+17` / `+4` | `<= 7359` (`<= +20` CLI waiver) | **PASS** |
| `train_slam.py` CLI flags | `241` | `236` | **`241`** | `+5` / `0` | `+5` default-OFF `[SCHED-B2, experimental]` | **PASS** |
| `train_slam.py` longest fn `training()` | `3109` | `3109` | **`3100`** | **`-9` / `-9`** | `<= 3109` (no growth waiver needed) | **PASS** |
| `ros_bridge.py` lines | `1319` | `1319` | `1319` | `0` | `0` delta | **PASS** |
| `replay_bridge.py` lines | `967` | `967` | `967` | `0` | `0` delta | **PASS** |
| `scene/__init__.py` lines | `2201` | `2201` | **`2201`** | **`0`** | `0` delta (hard invariant) | **PASS** |
| `scene/gaussian_model.py` lines | `1285` | `1285` | `1285` | `0` | `0` delta | **PASS** |
| `gaussian_renderer/__init__.py` lines | `286` | `286` | `286` | `0` | `0` delta | **PASS** |
| `output/stage_sota/gs_a6/source/repo` | Frozen | Frozen | Frozen | `0` | `0` changes (TB-1 invariant) | **PASS** |

*Note on working-tree baseline*: Prior to `SCHED-B2` edits, `train_slam.py` already had a `-13` line (`-5` duplicate flag) working-tree diff vs git HEAD (`7339 → 7326`, `241 → 236`). That pre-existing diff was strictly preserved without reverting it; `SCHED-B2` added `+17` net lines (`+5` tagged flags) on top of `7326`, landing at `7343` lines (`<= 7359` under both baselines).

---

## 2. Owned Modules & Function-Size Audit

| Path | Role | Size / Max Fn Length | Verification |
| --- | --- | --- | --- |
| [utils/sched_slam_adapter.py](../../utils/sched_slam_adapter.py) | Module-B online SLAM adapter (`SchedPoolFacade`, `SchedSlamAdapter`, `build_replay_pool`, `build_adapter`, `scale_loss`, `attach_stats`) | `<= 150` lines/fn (AST checked in `scripts/sched_b2_test.py`) | **PASS** |
| [scripts/sched_b2_test.py](../../scripts/sched_b2_test.py) | Pure-CPU parity, three-tier floor, IS weight, leave-snapshot, AST & CLI tag gate | `5/5` PASS in `/usr/bin/python3` and `surfel_splatting` | **PASS** |
| [cross_dataset/oxford_spires/sched_b2/build_sched_b2_workcopy.py](../../cross_dataset/oxford_spires/sched_b2/build_sched_b2_workcopy.py) | Isolated workcopy builder layered strictly on `oxf_full_b1_r3` | `--write` & `--check` consistent (`7` patched/bundled files) | **PASS** |
| [cross_dataset/oxford_spires/sched_b2/prepare_sched_b2.py](../../cross_dataset/oxford_spires/sched_b2/prepare_sched_b2.py) | Pure-CPU arm preparation & R3/R4 config validation | `cuda_initialized=false`, imports verified inside workcopy | **PASS** |
| [cross_dataset/oxford_spires/sched_b2/train_sched_b2.sh](../../cross_dataset/oxford_spires/sched_b2/train_sched_b2.sh) | Paired B0/B1 launcher (`oxford_guard` + `b1_leak_watchdog` + `gpu_laptop_emu` + private `roscore`) | `exit 0` on both `b0_r2` & `b1_r2`, `0` leaks, private `roscore` cleaned | **PASS** |
| [cross_dataset/oxford_spires/sched_b2/eval_sched_b2.py](../../cross_dataset/oxford_spires/sched_b2/eval_sched_b2.py) | Stage 1 NVS-128 + online $\Delta_{\mathrm{forget}}$ + telemetry summary | `exit 0` on both `b0_r2` & `b1_r2`, `216/216` snapshots evaluated | **PASS** |

---

## 3. CLI Flag Lifecycle Ledger (`[SCHED-B2, experimental]`)

All 5 new flags in `train_slam.py` remain default-OFF and tagged `[SCHED-B2, experimental]` in `help=`:

1. `--sched_b2_mode` (`choices=['off', 'forgetting_pool', 'three_tier']`, `default='off'`) — **experimental** (keep for `SCHED-B2-R2` IS-weight / `n_replay_sat` ablation)
2. `--sched_b2_use_is_weights` (`action='store_true'`, `default=False`) — **experimental** (primary ablation candidate for `in23` SSIM/LPIPS recovery)
3. `--sched_b2_u_floor` (`type=int`, `default=6`) — **experimental** (validated: lifted terminal window `min_updates` `1 → 6`)
4. `--sched_b2_p_replay_base` (`type=float`, `default=0.35`) — **experimental** (validated: cut evicted zero-replay `51.85% → 3.24%`)
5. `--sched_b2_snapshot_every` (`type=int`, `default=0`) — **experimental** (validated: paired `216/216` leave-window $\mathrm{PSNR}_{\mathrm{leave}}$ measurement with `0` errors)

---

## 4. Open Technical Debt / Follow-Up Items

1. **Pre-existing `GS-A5` `LatestCloudQueue` shutdown-drain race (`cloud:10434:duplicate dequeued`)**: Observed once in `b1_r2` during `measurement_budget_end`; lives inside frozen `oxf_full_b1_r3` / `scene/__init__.py` (`0` edits allowed in `SCHED-B2`). Should be tracked separately if full R4 cloud+RGB closure is required for TLS geometry evaluation.
2. **Stage 1 follow-up (`SCHED-B2-R2`)**: Ablate `--sched_b2_use_is_weights` OFF vs tighter clipping (`[0.5, 1.5]`) and tune `n_replay_sat` before scaling to 3-seed (`G8`), TLS geometry, and M3DGR D01 (Stage 2).
3. **Host I/O advisory**: On this desktop's 5400 RPM SMR HDD (`/dev/sda3`), active SQLite/log directories should be staged on `/dev/shm` tmpfs during 360 s runs and persisted to `output/graduation/` afterwards.
