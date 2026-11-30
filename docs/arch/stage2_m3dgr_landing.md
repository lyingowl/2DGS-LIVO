# Architect Landing Note — STAGE2-M3DGR

- **Task / Experiment ID**: `STAGE2-M3DGR` (Phase B — Live ROS M3DGR `Dynamic02` + `Occlusion01` Validation of Frozen Freeze Gate F1 `B / D / G`, mapped to [goal_tree.md](../../research/goal_tree.md) rows `G14`, `G15`, `G16`, `G4` / `G17` single-seed pilot)
- **Date (UTC)**: 2026-11-27
- **Resource Class**: Zero core SLAM edits (`0` delta on core files & `utils/*`) + Pure-CPU harness dry-run (`scripts/stage2_m3dgr_test.py`) → User-authorized serialized 8-arm Laptop-emulated 6 GB GPU live ROS execution (`140 s @ 1.0x` per arm)
- **Pre-registration**: [stage2_m3dgr_prereg.md](../graduation/stage2_m3dgr_prereg.md)
- **Dossier**: [STAGE2-M3DGR/meta.md](../../research/experiments/closed/STAGE2-M3DGR/meta.md)
- **Frozen Freeze Gate F1 Checkpoints**: [sched_b2_checkpoint.md](sched_b2_checkpoint.md) · [cred_d3_checkpoint.md](cred_d3_checkpoint.md) · [dens_g3_checkpoint.md](dens_g3_checkpoint.md) · [laptop_gpu_emulation.md](laptop_gpu_emulation.md)
- **Governance Gate ([protocol.md](../../research/protocol.md) §2a)**: **User-approved Phase B (`DEC-056` Freeze Gate F1)**; harness dry-run must pass independent audit before touching GPU 0.

---

## 1. Frozen Core Code-Health Baseline (`python3 research/tools/code_metrics.py`)

`STAGE2-M3DGR` enforces a **strict zero-core-edit invariant** — all runtime logic for Modules B, D, and G was frozen at Phase A close (`DEC-056`) and is consumed unmodified directly from the root repository:

```text
train_slam.py                      lines=  7474 flags= 256 longest=[(3072, 'training'), (372, 'training_report')]
ros_bridge.py                      lines=  1325 flags=   0 longest=[(264, '_pc_callback_impl'), (171, '_sync_callback_impl')]
replay_bridge.py                   lines=   967 flags=   0 longest=[(156, '_load'), (118, '_load')]
scene/__init__.py                  lines=  2210 flags=   0 longest=[(412, '_ingest_loop_impl'), (144, '__init__')]
scene/gaussian_model.py            lines=  1515 flags=   0 longest=[(158, '_merge_close_points_impl'), (118, 'extend_xyz')]
gaussian_renderer/__init__.py      lines=   286 flags=   0 longest=[(199, 'render'), (17, '_get_or_realloc_buffer')]
scripts/ {'entries': 386, 'tests': 92, 'runners': 19} utils modules 47
```

| File / Subsystem | Pre-Round Baseline | Permitted Delta in `STAGE2-M3DGR` | Invariant |
| --- | --- | --- | --- |
| `train_slam.py` | `7474` lines / `3072` `training()` / `256` flags | **`0` / `0` / `0`** | Frozen Freeze Gate F1 binary contract |
| `ros_bridge.py` | `1325` lines (`+6` `CRED-D2` ATS desawtooth + CPU pts) | **`0`** | Exercises live `/aft_mapped_to_init` ATS `accept_odom_stamp` |
| `replay_bridge.py` | `967` lines | **`0`** | Untouched |
| `scene/__init__.py` | `2210` lines (`+9` `CRED-D2` outside-lock train-only hook) | **`0`** | Zero held-out test leakage into `TemporalCredibilityMap` |
| `scene/gaussian_model.py` | `1515` lines (`_merge_close_points_impl = 158`) | **`0`** | Frozen `DENS-G2`/`G3` hooks |
| `gaussian_renderer/__init__.py` | `286` lines | **`0`** | Untouched |
| `utils/*` (`47` modules) | [sched_slam_adapter.py](../../utils/sched_slam_adapter.py), [cred_slam_adapter.py](../../utils/cred_slam_adapter.py), [dens_slam_adapter.py](../../utils/dens_slam_adapter.py), [gpu_laptop_emu.py](../../utils/gpu_laptop_emu.py) | **`0`** | Frozen Freeze Gate F1 adapters & emulator |
| `output/stage_sota/gs_a6/source/repo` | Frozen TB-1 | **`0`** | TB-1 immutability invariant |

---

## 2. Landing Locations (`<id>_*` Compliant Harness & Outputs)

All new scripts follow [code_health.md](../../research/code_health.md) `<id>_*` naming under `scripts/stage2_m3dgr/` (one-off experiment runners) and `scripts/stage2_m3dgr_test.py` (pre-GPU dry-run gate):

| Component | Target Path | Responsibility & Contract |
| --- | --- | --- |
| Arm launcher & bag publisher wrapper | `scripts/stage2_m3dgr/run_stage2_m3dgr.py` (or `.sh` runner under `scripts/stage2_m3dgr/`) | Launches private loopback `roscore`, deterministic `rosbag` / timed record publisher for local `derived_dynamic02.bag` (`144.52 s`) & `derived_occlusion01.bag` (`141.99 s`), `utils.gpu_laptop_emu` (`6144 MiB` cap + `external_hw_lock` `100.0 W / 1455 MHz` + 1 Hz telemetry), pinned `OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1` on `CRED-D3` arms, R3/R4 `stop_gate` + `identity_split.json` isolation, and stages active SQLite/logs in `/dev/shm` before persisting to `output/graduation/stage2_m3dgr/<arm>/`. |
| Post-run evaluator | `scripts/stage2_m3dgr/eval_stage2_m3dgr.py` | Evaluates DEC-014 `fixed40` full-image PSNR/SSIM/LPIPS (mean & median), `D02` post-hoc `outside_box_psnr` / `strict_bg_ssim` / `inside_box_psnr` (`fixed40_eval_boxes.json`), `identity_split.json` leak check (`0` leaks), online $\Delta_{\mathrm{forget}}$ (`sched_b2_leave_snapshots.jsonl` vs terminal checkpoint), `cred_d2_summary.json` + per-keyframe `cred_d2_log.csv` (`odom_accepted/rejected`, `P95`, `q_mean`, `dyn_ratio`, `C_i`), `fps_log.csv`, `gpu_telemetry_summary.json`, `terminal_N`, and writes `stage2_m3dgr_arm_summary.json`. |
| Pure-CPU dry-run gate | `scripts/stage2_m3dgr_test.py` | Pure CPU (`CUDA_VISIBLE_DEVICES=""`): dry-runs CLI generation for all 8 arms, verifies exact Freeze Gate F1 flags, zero YOLO / legacy dynamic mask flags, `code_metrics.py` unchanged (`7474 / 3072 / 256`), and zero external `/media/` path references. |
| Raw run outputs | `output/graduation/stage2_m3dgr/<arm>/` | Persistent per-arm artifacts for `d02_{b0,b3a,d3,bd3,bdg3}` and `occ_{b0,bd3,bdg3}` plus `launch_ledger.jsonl`. |

---

## 3. Verified Local Input Data Contract (Zero `/media/` Dependencies)

Both datasets are verified present on local disk with frozen record-level manifests and zero external drive mounts:

| Dataset | Local Derived Bag & Size | Topics & Duplicate Odom Headers | Calibration & Pose Chain (`fixed40_eval_manifest.json`) | Frozen Split (`identity_split.json`, `target = 140.0 s`) | Post-Hoc Eval Boxes |
| --- | --- | --- | --- | --- | --- |
| **M3DGR `Dynamic02` (`D02`)** | `output/stage_sota/dyn_v1/replay/run/derived_dynamic02.bag` (`1,484,162,104 B`, `11,562` records, `144.52 s`) | `/rgb_img` (`2,890`), `/aft_mapped_to_init` (`2,891`, **`214` dup headers**), `/cloud_registered` (`5,781`, `1,851` dup) | `config/pinhole_m3dgr.yaml` scaled `0.5x` -> `320×240` (`fx=303.90, fy=303.92, cx=164.40, cy=122.77`); **`pose_chain = imu_fastlivo`** | `2,799` valid RGB (`2,449` train / `350` test / **`40` `fixed40`**; `91` after target) | `output/stage_sota/dyn_v1/final_eval/eval_boxes/fixed40_eval_boxes.json` (`40` rows: `20` w/ boxes [`30` boxes, `dilate=5, conf=0.25`], `20` empty) — **post-hoc eval ONLY** |
| **M3DGR `Occlusion01` (`OCC01`)** | `output/stage_sota/cross_c1/replay/run/derived_occlusion01.bag` (`1,476,715,562 B`, `11,362` records, `141.99 s`) | `/rgb_img` (`2,840`), `/aft_mapped_to_init` (`2,841`, **`246` dup headers**), `/cloud_registered` (`5,681`, `1,891` dup) | Same `config/pinhole_m3dgr.yaml` `320×240` intrinsics; **`pose_chain = lidar_legacy`** | `2,790` valid RGB (`2,441` train / `349` test / **`40` `fixed40`**; `41` after target, `9` no_pair) | None (full-image `fixed40` occlusion recovery + online forgetting + telemetry) |

*Critical pose-chain invariant*: `D02` uses **`--pose_chain imu_fastlivo`** (with `T_imu_lidar` from `dyn_v1/input/fixed40_eval_manifest.json`), whereas `OCC01` uses **`--pose_chain lidar_legacy`** (matching `cross_c1/input/fixed40_eval_manifest.json`). The harness MUST enforce each dataset's declared pose chain verbatim without cross-pollinating them.

---

## 4. CLI Flag Lifecycle (`0` New Flags)

- **New CLI flags added in `STAGE2-M3DGR`**: **`None`** (`256 -> 256`).
- **Strictly disabled legacy flags across ALL 8 arms**: `--dynamic_mask_from_residual`, `--dynamic_mask_from_depth`, `--dynamic_mask_load_dir`, `--exclude_dynamic_from_rgb_loss`, `--prune_dynamic_gaussians`, `--dynamic_cleanup_external` (all OFF; `semantic_prior_strength = 0.0`).
- **Active Freeze Gate F1 experimental flags** (already tagged `[SCHED-B2, experimental]`, `[CRED-D2, experimental]`, `[DENS-G2, experimental]`, `[DENS-G3, experimental]`): frozen at their `DEC-056` values with zero mid-round tuning.
