# Architect Landing Note — CRED-D2

- **Task / Experiment ID**: `CRED-D2` (Phase 2 Integration Round 2, mapped to [goal_tree.md](../../research/goal_tree.md) row `G15` / Module D, Innovation I, Priority #2)
- **Date (UTC)**: 2026-11-26
- **Resource Class**: Pre-GPU CPU adapter & verification (`scripts/cred_d2_test.py`, `0 GPU`, `0` core SLAM edits) → User-authorized Track B evaluation & Track A 6 GB Laptop-emulated GPU online integration
- **Pre-registration**: [cred_d2_prereg.md](../graduation/cred_d2_prereg.md)
- **Upstream Hardened Module**: [cred_dynamic.py](../../utils/cred_dynamic.py) · [cred_d1_checkpoint.md](cred_d1_checkpoint.md) · [cred_d1_report.md](../graduation/cred_d1_report.md)
- **Governance Gate (`protocol.md` §2a)**: **`planned` — AWAITING EXPLICIT USER CORE-EDIT & GPU AUTHORIZATION**. At pre-GPU prep completion, `0` core SLAM files are modified for `CRED-D2` and `0` GPU runs have started.

---

## 1. Baseline Code-Health Metrics (`code_health.md` / `cred_d1_checkpoint.md`)

Canonical pre-integration baseline (`python3 research/tools/code_metrics.py`, `cred_d1_checkpoint.md` §1):

```text
train_slam.py                      lines=  7339 flags= 241 longest=[(3109, 'training'), (372, 'training_report')]
ros_bridge.py                      lines=  1319 flags=   0 longest=[(264, '_pc_callback_impl'), (168, '_sync_callback_impl')]
replay_bridge.py                   lines=   967 flags=   0 longest=[(156, '_load'), (118, '_load')]
scene/__init__.py                  lines=  2201 flags=   0 longest=[(404, '_ingest_loop_impl'), (143, '__init__')]
scene/gaussian_model.py            lines=  1285 flags=   0 longest=[(169, '_merge_close_points_impl'), (102, 'extend_xyz')]
gaussian_renderer/__init__.py      lines=   286 flags=   0 longest=[(199, 'render'), (17, '_get_or_realloc_buffer')]
```

*Coordination note*: `SCHED-B2` (`G14`, Priority #1) is approved to modify `train_slam.py` independently (up to `+20` CLI lines, `training() <= 3109`). `CRED-D2` makes **zero edits** to any core SLAM file until explicit user sign-off, and when later wired will re-baseline `code_metrics.py` against the post-`SCHED-B2` commit while keeping `training()` net growth strictly **`<= 0`** lines.

---

## 2. Planned Landing Places & Interface Contract (Pre-Approval Blueprint)

| Component | Target Path & Exact Line Ranges | Design & Budget Contract ([code_health.md](../../research/code_health.md)) |
| --- | --- | --- |
| Adapter module (pre-built, pure CPU) | [cred_slam_adapter.py](../../utils/cred_slam_adapter.py) | Wraps hardened [cred_dynamic.py](../../utils/cred_dynamic.py) behind `SlamCredibilityAdapter` + `build_credibility_adapter(slam_args)`; pure Python/NumPy/OpenCV (`0` `torch`/CUDA/ROS imports, every function `<= 150` lines); `mode='off'` exact passthrough (`None` / `True` / `1.0`, zero OpenCV calls). |
| Pre-GPU CPU test suite (pre-built) | [cred_d2_test.py](../../scripts/cred_d2_test.py) | Strictly `<id>_*` named; verifies `mode='off'` exact passthrough, synthetic + real frozen D02 `320×240` `q_hat`/`C_i` contracts, Module B handoff, 4-thread `RLock` concurrency, pinned 1-thread CPU `P95 <= 20.0 ms`, AST max function length `<= 150`, and `0` `CRED-D2` edits in core SLAM files. |
| `ros_bridge.py` hook (a) *(planned)* | `SLAMDataBridge.__init__` (`L102-146`), `_sync_callback_impl` (`L694-753`), `get_lidar_depth_with_metadata` (`L1156-1231`) | Accept optional `cred_adapter=None`. When `--cred_d2_odom_desawtooth` is ON, call `cred_adapter.accept_odom_stamp(odom_msg.header.stamp.to_nsec())` at `L695` (before decoding/enqueue) to suppress `<= 25 ms` FAST-LIVO2 dual-branch sawtooth pairs (`DIAG-D`: `16.79 -> 4.77 mm`). Expose CPU `best['xyz']` reference via existing `_pc_cache` lookup (`L1165, L1230`) so credibility projection stays pure CPU without CUDA-to-host sync. (`<= +8` lines in `ros_bridge.py`; `0` lines when OFF.) |
| `scene/__init__.py` hook (b) *(planned)* | `CameraProvider.__init__` (`L287-320`), `_ingest_loop_impl` (`L1063-1073`) | Accept optional `cred_adapter=None`. Immediately **outside `_cameras_lock`** at `L1068-1073` (mirroring `_notify_dynamic_order` — after pose filtering, split resolution, and rate limiting), for **`not is_test_frame` accepted train frames only**, call `res = cred_adapter.process_keyframe(...)` and `cred_adapter.attach_to_camera(cam, res)`. Guarantees: (i) **zero held-out test leakage** into `TemporalCredibilityMap`, (ii) **zero `_cameras_lock` / `gaussians_lock` hold** during ~14 ms CPU optical flow, (iii) graceful fail-open (`q_hat=None, C_i=1.0`) if depth is missing or adapter is `off`. (`<= +12` lines in `scene/__init__.py`.) |
| `train_slam.py` hook (c) *(planned)* | `training()` setup (`L4051-4091`), RGB/depth loss block (`L5385-5471`), Module B handoff, CLI parser (`L7143-7168`) | **Net `training()` growth `<= 0` lines** (no `training()` growth waiver needed): extract the existing 30-line `static_pixel_mask` & masked L1 block (`L5385-5414`) into a module-level helper `_compute_weighted_rgb_loss(...)` (`<= 60` lines), reducing `training()` by `~24` lines while adding 1-line `cred_adapter = build_credibility_adapter(slam_args)` at `L4051`, 1-line weighted loss call at `L5385` (when `--cred_d2_loss_weight` is ON), and 1-line `cred_adapter.get_frame_credibility(uid)` passthrough into Module B (`--cred_d2_feed_sched_b`). |
| Frozen reference | `output/stage_sota/gs_a6/source/repo` | Untouched (`0` changes per TB-1 invariant). |

- **Scope & Waiver Notice (for future user approval)**: `train_slam.py` parser definitions add 6 default-OFF CLI flags (`<= +20` net lines in `if __name__ == "__main__":`), while `training()` shrinks net (`<= 0` line delta, strictly `<= 3109`). `ros_bridge.py` (`<= +8` lines) and `scene/__init__.py` (`<= +12` lines) remain thin delegation calls with zero new algorithms inside core SLAM files.

---

## 3. Single-Thread CPU Pinning Contract (`cred_d1_checkpoint.md` §3)

`CRED-D1` proved that unpinned 16-thread OpenCV/OpenBLAS contention on `320×240` frames inflates Farneback optical flow P95 latency from **`15.44 ms`** to **`22.95 ms`** (violating the Track B `<= 20.0 ms` budget). Therefore `CRED-D2` enforces a two-layer pinning contract:

1. **Launcher environment variables** (required in all Track B / Track A run scripts when `--cred_d2_mode != off`):
   ```bash
   OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1
   ```
2. **In-process OpenCV guard** ([cred_slam_adapter.py](../../utils/cred_slam_adapter.py) `pin_single_thread_cpu`):
   - Automatically invokes `cv2.setNumThreads(1)` inside `SlamCredibilityAdapter.__init__` whenever `mode != 'off'` and `pin_cv2_single_thread=True`, and records `{cv2_num_threads, omp_num_threads, openblas_num_threads, cv2_pinned, env_pinned}` in `adapter.stats()['thread_info']`.
   - When `mode == 'off'`, `cv2.setNumThreads` is **never called** (zero side effects on legacy runs).

---

## 4. Module D → Loss / Module B / Module G Data Contract

`SlamCredibilityAdapter.process_keyframe(...)` returns `None` when `mode == 'off'`, and otherwise returns a `CredibilityResult` carrying two canonical outputs:

1. **Per-pixel soft static posterior `q_hat`** (`np.ndarray`, shape `(H, W)`, dtype `float32`, values in `[0.0, 1.0]`):
   - **RGB & Depth Loss Masking** (`train_slam.py` when `--cred_d2_loss_weight`): converted via `compute_soft_l1_weight_map(q_hat)` (`clip(q_hat, cred_d2_soft_floor, 1.0)`, default floor `0.05`) to weight per-pixel photometric L1 (and optionally LiDAR Huber depth loss) in accordance with the §4.2 soft-posterior risk bound $|\mathbb E[\hat q\ell] - \mathbb E[q\ell]| \le M\,\mathbb E|\hat q - q|$.
   - **Module G (`DENS-G2`)** ([dens_adaptive.py](../../utils/dens_adaptive.py)): passed directly as `static_cred_maps[idx]` to `filter_multiview_fov_spawn(...)` (`tau_static_spawn = 0.55`) and `DelayedFusionBuffer.step(...)` (`tau_static_densify = 0.65`), plus `states` (`STATE_STATIC=0, STATE_UNCERTAIN=1, STATE_DYNAMIC=2`) and `dynamic_mask` (`states == STATE_DYNAMIC`).
2. **Per-keyframe scalar credibility `C_i`** (`float` in `[0.0, 1.0]`, computed as `mean(q_hat[valid_dense])` with neutral fallback `1.0` when `valid_dense` is empty):
   - **Module B (`SCHED-B2`)** ([sched_budget.py](../../utils/sched_budget.py)): queried lock-safely via `adapter.get_frame_credibility(frame_uid, default=1.0)` and passed as `credibility=C_i` into `ThreeTierBudgetScheduler.admit_window_frame(...)`, `ForgettingAwareReplayPool.offer(...)`, and `note_update(...)`. Bounded LRU storage (`max_cred_cache=4096`, `max_qhat_cache=64`) guarantees $O(1)$ memory across long runs.

---

## 5. CLI Flag Lifecycle (`[CRED-D2, experimental]`, All Default OFF)

All 6 planned flags in `train_slam.py` (`if __name__ == "__main__":`) default to OFF/inert and carry `[CRED-D2, experimental]` in `help=`:

1. `--cred_d2_mode` (`choices=['off', 'fast_preset', 'full', 'adaptive_cov_only']`, `default='off'`, `[CRED-D2, experimental]`)
2. `--cred_d2_odom_desawtooth` (`action='store_true'`, `default=False`, `[CRED-D2, experimental]`)
3. `--cred_d2_loss_weight` (`action='store_true'`, `default=False`, `[CRED-D2, experimental]`)
4. `--cred_d2_soft_floor` (`type=float`, `default=0.05`, `[CRED-D2, experimental]`)
5. `--cred_d2_feed_sched_b` (`action='store_true'`, `default=False`, `[CRED-D2, experimental]`)
6. `--cred_d2_log_csv` (`type=str`, `default=''`, `[CRED-D2, experimental]`)
