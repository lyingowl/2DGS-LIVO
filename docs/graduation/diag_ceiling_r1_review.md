# Independent Review & Architect Checkpoint: DIAG-CEILING-R1

- **Experiment ID**: `DIAG-CEILING-R1` (`G10 / G14 / G15 / G16`)
- **Reviewer / Architect**: Codex (`codex_ask`, `read-only`, `effort="medium"`, commit `e6645e3`)
- **Verdict**: **`PASS WITH ERRATA`** (Architect Sign-Off: `0` core SLAM edits; **Pivot to 5-minute `FAST-LIVO2` frontend localization diagnostic approved**)

---

## 1. Architect Code-Health & Diff Review

- **Core SLAM Boundary**: `git diff --stat 5c89791..HEAD` confirms `0` edits to `train_slam.py` (`7544` lines, `training()=3059`, `278` flags), `scene/__init__.py` (`2317`), `scene/gaussian_model.py` (`1524`), `ros_bridge.py` (`1325`), `replay_bridge.py` (`967`), and frozen `A6`. Only 4 diagnostic scripts were added under `scripts/diag_ceiling_r1/`.
- **Codex Code Review Findings & Post-Review Reconciliation**:
  1. **Swapped `(it, n_g)` unpack (`plateau.py:155`)**: `eval_stage2_m3dgr._eval_fixed40_and_forgetting` returns `(fixed40, forgetting, iteration, n_gaussians)`, which Attempt #3 unpacked as `(n_g, it)`. *Reconciled*: Fixed unpack order in [`plateau.py`](../../scripts/diag_ceiling_r1/plateau.py), preserved Attempt #3 `plateau_summary.json` verbatim on disk with an explicit Erratum in the report, and added deterministic field normalization in [`analyze.py`](../../scripts/diag_ceiling_r1/analyze.py) so `analysis.json` records `iteration = 3,898 / 10,000 / 15,000` and `n_gaussians = 224,706`.
  2. **Validation guards (`plateau.py:76,132`)**: Initial `plateau.py` accepted `records` missing or single-frame/non-finite parity diffs. *Reconciled*: Updated `_assert_no_test_leak` to require non-empty `records` and `_verify_zero_step_parity` to check `math.isfinite` and `len(diffs) >= 10` (Attempt #3 actually checked `350` test timestamps, `40` `fixed40` GT MD5s, and `50` finite parity frames with max diff `0.000304 dB`).
  3. **Reporting denominators & pivot rule (`analyze.py`)**: Codex flagged `updates_per_sec` using a fixed `140 s` stream denominator (`21.15` vs `16.77` over `176.61 s` wall clock) and `pivot_rule_met` checking full-image `<= 2.50 dB` only. *Reconciled*: Renamed field to `updates_per_140s_stream`, documented wall-clock rate in the report, and updated `pivot_rule_met` to require both `full` and `outside_box` gains `<= 2.50 dB` (`+0.5986` and `+0.5335 dB` both satisfy it).

---

## 2. Independent Scientific Verdict (Codex Summary)

### Track A — Online (`d02_dg_ssim_s1`)
- The completed `D+G+SSIM` arm delivered `16.3148 dB` (`-0.6203 dB` vs `d02_b0_s1`, `-0.1813 dB` vs `d02_bdg_s1`), `17.5797 dB` outside-box, and `12.92 cm` raw ATE RMSE (`0` leaks).
- The early `34 s` stall (`iter 0 -> 1`) counts against deployed online stability and confounds single-factor attribution to `D+G+SSIM`: the arm admitted `51` vs `82` training keyframes and ran `2,961` vs `3,898` updates (`19` vs `50` evicted records).
- Attempt #2 Stage 2 timed out inside CPU bag decoding before GPU optimization and supplies no convergence evidence.

### Track B — Offline (`d02_plateau_s1` on `d02_b0_s1`)
- Zero-step parity reproduces `d02_b0_s1` (`mean = 4.77e-5 dB`, `max = 3.04e-4 dB`), and leak checks passed with `0` overlaps.
- Continuing `224,706` fixed surfels over the `82` admitted train views yielded **`+0.0791 dB` outside-box from `10k` to `15k`** (`18.6809 -> 18.7600 dB`) and **`+0.5986 dB` full / `+0.5335 dB` outside-box from `B0` to `15k`** (`16.9351 -> 17.5336 dB`), while `LPIPS` still improved modestly (`0.4738 -> 0.4657`).
- **Scope boundary**: This establishes diminishing PSNR returns for this checkpoint, these 82 views, and fixed surfel count with trainable parameters; separate 30k offline densification (`OFF-Q1 = 19.44 dB`, `EXT-G1 = 20.23 dB`) remains an independent reference, and `--no-hw-lock` offline runtime provides no online timing comparison.

---

## 3. Next-Checkpoint Design Requirements (Frontend Pivot)

Codex endorsed pivoting to a **5-minute localization diagnostic** on native `640×480` raw M3DGR bags and specified three non-negotiable measurement rules for its preregistration (pending user approval):
1. Compare baseline `FAST-LIVO2` and synchronous pre-ESIKF gating on the exact same raw segment.
2. Record the **post-update filter pose** on matched timestamps alongside `ATE/RPE`, accepted visual/LiDAR measurement counts, and update latency (explicitly addressing the verified `LIVMapper.cpp` `handleVIO` non-published odometry interface).
3. Evaluate any static 2DGS/3DGS map prior as a **separate increment** with the map built independently of the evaluation segment, keeping gate vs map-prior attribution cleanly separated.
