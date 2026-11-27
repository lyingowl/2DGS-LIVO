# Experiment dossier: OXF-RAM-FIX

- Goal (research/goal_tree.md row): G6 (supports G7)
- Step card: Fix `fastlivo_mapping` unbounded `Feature::img_` retention & `patch_temp`/`warp_map` leaks via opt-in `vio/feat_map_max_frame_age: 400` (`feat_map_prune_interval: 20`) + `malloc_trim(0)` in `oxford_spires.yaml` (default `0` = off for all other configs), rebuild `FAST-LIVO2`, and verify bounded RAM + complete `361 s` replay covering `first_kf -> last_out` with legacy vs GATE trace and metadata isolation audit.
- Architect: landing note [oxf_ram_fix_landing.md](../../../../docs/arch/oxf_ram_fix_landing.md) · close checkpoint [oxf_ram_fix_checkpoint.md](../../../../docs/arch/oxf_ram_fix_checkpoint.md) (`ok`)
- Status: closed
- Opened / closed (UTC): 2026-11-19 / 2026-11-19
- Plan section: `plan.md` `#oxf-ram-fix` · Snapshot before: [plan_history_oxf_ram_fix_before_20261119.md](../../../archive/plan_history/plan_history_oxf_ram_fix_before_20261119.md) · Snapshot close: [plan_history_oxf_ram_fix_close_20261119.md](../../../archive/plan_history/plan_history_oxf_ram_fix_close_20261119.md)
- Resource class: CPU/ROS · Budget / stop rule: single `361 s` derivation / `600 s` controller wall / `<= 45 min` package; `--max-gib 1.8171 --total-cap-gib 18.1`; `MemAvailable < 1 GiB` guard unchanged; B1/GPU forbidden.

## Roles and actual tools

| Role | Tool / model / session id |
|---|---|
| Planner / Coder / Architect | Antigravity `Gemini 4 Hydrogen (High)` (current session `afee8435-edc5-46d5-beef-4b2676d7bc6a`) |
| Reviewer | Independent Antigravity `Gemini 4 Hydrogen (High)` read-only subagent (`824b1afb-8d30-4a9d-8efe-e76a38c48a57`, `ACCEPT`) |

## Links

- Prereg: [oxf_ram_fix_prereg.md](../../../../docs/graduation/oxf_ram_fix_prereg.md)
- Interface (docs/arch): [oxf_ram_fix_landing.md](../../../../docs/arch/oxf_ram_fix_landing.md) · [oxf_ram_fix_checkpoint.md](../../../../docs/arch/oxf_ram_fix_checkpoint.md)
- Report: [oxf_ram_fix_report.md](../../../../docs/graduation/oxf_ram_fix_report.md)
- Review: [oxf_ram_fix_review.md](../../../../docs/graduation/oxf_ram_fix_review.md)
- Scripts: `cross_dataset/oxford_spires/oxf_ram_fix/{run_ram_fix_host.sh,verify_ram_fix.py}`
- Raw output: `output/cross_dataset/oxford_spires/runs/20261119T_oxf_ram_fix/` (`ram_obs_samples.jsonl` `2,005,447 B`, `ram_analysis/ram_obs_analysis.json`, `b0_analysis/b0_r1_summary.json`, `fix_verification/fix_verification_summary.json`)

## Facts / interpretation / unknowns

- **Facts**:
  1. **C++ root cause & fix**: In `FAST-LIVO2`, every `Feature` held `cv::Mat img_ = img;` (`1440×1080` `CV_8UC1` = `1.483 MiB`) in an unpruned `VIOManager::feat_map` (`94.3%` of frames pinned across `586,064` `VisualPoint`s in `OXF-RAM-OBS`), while `vio.cpp:1854` printed LIO `voxel_map_.size()` due to parameter shadowing (`const unordered_map<VOXEL_LOCATION, VoxelOctoTree *> &feat_map`). Also fixed `new float[patch_size_total]` leak when `!add_flag` (`vio.cpp:927`), `warp_map.clear()` leak when `!normal_en` (`vio.cpp:369`), and `is_converged_ = false` reset in `VisualPoint::deleteFeatureRef`. Added opt-in `vio/feat_map_max_frame_age` (default `0` = off; set to `400` frames / `prune_interval=20` in `config/oxford_spires.yaml`) + `malloc_trim(0)`.
  2. **Bounded RAM across full `361 s` window**: Single host run `20261119T_oxf_ram_fix` completed cleanly (`controller_exit_code = 0`, `status = "complete"`, `428.004 s` wall / `361.146 s` bridge source). `433` 1 Hz `/proc` samples (`0` missed ticks, `1.913 MiB <= 10 MiB`) showed **`fast_livo` Peak `Pss` dropped `11,210.132 → 1,279.691 MiB` (`-88.6%`)**, Peak `Anonymous` `11,199.883 → 1,247.648 MiB` (`-88.9%`), late-stage (`150.25–361.95 s`) wall slope **`+33.0117 → -0.0218 MiB/s`**, host min `MemAvailable` **`1,040.648 → 9,069.645 MiB` (`8.857 GiB`)**, and tree `Swap` **`177.184 → 0.000 MiB`**. `322` prune cycles (`cutoff_id: 20 → 6440`) evicted `751,445` features, `746,506` visual points, and `99,959` empty buckets, bounding live visual buckets at `7,400–12,163`.
  3. **Trajectory consistency (`0–287 s`)**: Over `5,150` common keyframe UIDs shared with unpruned `OXF-RAM-OBS`, SE3-aligned trajectory RMSE is `0.00742 m` (`7.42 mm`, median `5.70 mm`, p95 `12.03 mm`, max `49.76 mm`, rotation `0.414°`).
  4. **Full-window B0 verification**:
     - `b0_derivation = PASS`: `6,725` keyframes + `3,743` clouds (`1,273,787,643 B` `.npz`), span `cam0:1710256665.278851035 → cam0:1710257026.474742684` (`361.196 s`), `covers_first_kf = true`, `covers_last_out = true`, `0` non-monotone, `0` gaps `> 0.5 s`.
     - `b0_legacy_vs_gate_trace = PASS`: `0` true adjacent source jumps `> 2 m` or `> 45°`; Legacy `180` accepted, self-locked at `idx=4902` (`cam0:1710256927.275812969`, `step_m=2.028 m`), `last_accepted_ge_last_out = false`; **GATE `249` accepted, `0` outlier, last accepted `cam0:1710257026.124746684` (`+6.40 s` past `target_last_out`), `last_accepted_ge_last_out = true`**, covering `105/105` `out` and `23/23` `in` timestamps.
     - `b0_isolation_audit = PARTIAL_METADATA_ONLY`: all `128/128` held-out UIDs (`23` `in` + `105` `out`) in span; `6,725` keyframes + `3,743` clouds have `0` test, `0` unknown, `0` missing color-source matches; counterexample fixture `fixture_passed = true`.
- **Interpretation**: The frontend RAM bottleneck and B0 full-window replay/admission/metadata-isolation gates are completely resolved and handed off to Planner (`output/cross_dataset/oxford_spires/runs/20261119T_oxf_ram_fix/replay/`).
- **Unknown / not measured**: `b0_training_cache_and_full_isolation` (live `CameraProvider` training/test cache isolation & physical image source verification during GPU training) and `b0_exploratory_appendix` (cross-run common-frame `out105` geometry comparison & GPU NVS quality) remain `not_measured` until Planner/user approves B1 GPU training.

## Launch ledger

| # | UTC | Command snapshot | Touched CUDA | Outcome |
|---|---|---|---|---|
| 1 | `2026-11-19T02:23:21Z → 02:30:29Z` | `bash cross_dataset/oxford_spires/oxf_ram_fix/run_ram_fix_host.sh` (`--max-gib 1.8171 --total-cap-gib 18.1 --duration-sec 361 --wall-timeout-sec 600`) | `false` (`CUDA_VISIBLE_DEVICES=""`) | `exit 0` (`status="complete"`, `428.004 s` wall / `361.146 s` source; `6,725` keyframes + `3,743` clouds; `fast_livo` Peak `Pss = 1,279.691 MiB`, min `MemAvailable = 9,069.645 MiB`) |
