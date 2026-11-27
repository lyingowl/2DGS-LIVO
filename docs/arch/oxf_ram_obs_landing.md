# Architect landing — OXF-RAM-OBS — 2026-11-18 UTC

## 1. Scope and code-health baseline

Baseline via `python3 research/tools/code_metrics.py`:
- `train_slam.py`: `7339` lines, `241` flags, longest `training()` `3109` lines
- `ros_bridge.py`: `1319` lines, `0` flags
- `replay_bridge.py`: `967` lines, `0` flags
- `scene/__init__.py`: `2201` lines, longest `_ingest_loop_impl` `404` lines
- `scene/gaussian_model.py`: `1285` lines; `gaussian_renderer/__init__.py`: `286` lines
- `scripts/`: `379` entries; `utils/`: `40` modules

This round adds **zero** edits and **zero** new CLI flags to core SLAM files (`train_slam.py`, `scene/__init__.py`, `ros_bridge.py`, `replay_bridge.py`), `output/stage_sota/gs_a6/source/repo`, or frozen Oxford integration tools (`output/cross_dataset/oxford_spires/integration/tools/oxford_run_controller.py`, `oxford_bridge_consume.py`, `integration/source/repo/`).

## 2. Landing location and interface contract

New scripts land solely under `cross_dataset/oxford_spires/oxf_ram_obs/`:
1. `observe_ram_obs.py`: External 1 Hz read-only `/proc` numerical observer and post-run summary/analysis helper (separate `analyze_ram_obs.py` if cleaner, keeping functions small and single-purpose).
   - Launches `oxford_run_controller.py` as its direct child (preserving `oxford_run_controller.py` and `oxford_bridge_consume.py`'s existing `MemAvailable < 1 GiB` guard untouched).
   - Captures pre-launch baseline `/proc/meminfo` ticks, then samples at 1 Hz until controller exit, plus a post-exit `/proc/meminfo` sample.
   - Discovers experimental PIDs exclusively via recursive traversal of `/proc/<controller_pid>/task/*/children` (no host-wide PID scan, no `/proc/<pid>/mem` reads).
   - Reads `/proc/meminfo` numerical fields and per-PID `/proc/<pid>/smaps_rollup` (`Pss`, `Pss_Anon`, `Pss_File`, `Pss_Shmem`, `Private_Dirty`, `Anonymous`, `Rss`, `Swap`, `SwapPss`), falling back to `/proc/<pid>/status` (`VmRSS`, `VmSwap`, `RssAnon`, `RssFile`, `RssShmem`) only when `smaps_rollup` is unreadable, recording explicit missing/unreadable counters.
   - Incrementally reads `RUN_DIR/launch.log` to align `source_elapsed_sec` (`Get image, its header time:`) and `Sparse Map Size` with `utc_ts` and monotonic `wall_elapsed_sec`.
   - Enforces a hard `<= 10 MiB` (`10 * 1024 * 1024` B) cap on the 1 Hz numerical log (`ram_obs_samples.jsonl`).
2. `run_ram_obs_host.sh`: Host preflight + launcher modeled on `cross_dataset/oxford_spires/oxf_full_b0/run_r1_host.sh`, with approved parameters `--max-gib 1.8171`, `--total-cap-gib 17.1`, `--duration-sec 361`, `--wall-timeout-sec 600`, `--reserve-mib 512`, `--log-reserve-mib 64`, `--min-free-gib 4`, `CUDA_VISIBLE_DEVICES=""`, and fresh `budget_root` `_tree_bytes` preflight check stopping immediately if headroom `< 1,951,096,268` B.

## 3. Equivalence and verification

- Verify `observe_ram_obs.py` process-tree discovery and numerical parsing on a short harmless child command before running the single approved host derivation.
- At round close, re-run `python3 research/tools/code_metrics.py` and append the Architect checkpoint to confirm zero core growth and zero core flags.
