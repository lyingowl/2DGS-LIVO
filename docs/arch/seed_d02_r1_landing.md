# SEED-D02-R1 Architect landing note

2026-12-02 · G8 / G14 / G15 / G16 · [preregistration](../graduation/seed_d02_r1_prereg.md)

Baseline (`python3 research/tools/code_metrics.py`): `train_slam.py` 7,544 lines, `training()` 3,059 lines, 278 flags; `scene/__init__.py` 2,315 lines; `scripts/` 402 entries, `utils/` 54 modules. Zero changes to `train_slam.py` or frozen `output/stage_sota/gs_a6/source/repo`.

- **Landing**:
  - `PointCloudProvider.__init__` in `scene/__init__.py`: accept optional `seed=None`, resolve `_pc_seed = seed if seed is not None else getattr(slam_args, 'seed', None)`, and store `self._sample_rng = np.random.default_rng(None if _pc_seed is None else int(_pc_seed))`.
  - `PointCloudProvider._sample_pointcloud` in `scene/__init__.py`: use `self._sample_rng` instead of creating an unseeded `np.random.default_rng()` on every incoming cloud.
  - Runner, unit test, and analyzer live exclusively under `scripts/seed_d02_r1/` (`test_seed_rng.py`, `run.py`, `analyze.py`).
- **Verification**:
  - Pin `PointCloudProvider` sampling determinism and seed separation (`seed=1/2/3`, `seed=None` fallback, untouched global `random`/`np.random`) in `scripts/seed_d02_r1/test_seed_rng.py`.
  - Run existing Phase A/B/D/G CPU gates (`cred_d2_test.py`, `dens_g2_test.py`, `test_sched_b1.py`, `cloud_batch_r1/test_batch.py`) and `seed_d02_r1/run.py --dry-run`.
  - Ensure `run.py` verifies `b0` without expecting `cred_d2_summary.json` (since `--cred_d2_mode off` on `b0` skips `cred_d2_summary.json`), passes per-seed `terminal_N(b0, s)` to `d02_bdg_s{s}`, and enforces `0` leaks, `<= 6144 MiB` VRAM, and `trajectory_refined == trajectory_raw_odom` across all 6 arms.
- **Close gate**: run `python3 research/tools/code_metrics.py` (`train_slam.py=7544`, `training()=3059`, `flags=278` unchanged) and `python3 research/tools/check_links.py`, record Architect checkpoint after independent Codex review.
