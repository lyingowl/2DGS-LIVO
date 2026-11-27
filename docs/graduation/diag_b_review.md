# REV-DIAG-B: Independent Review Report (`DIAG-B` / `DIAG-B0`)

- **Reviewer**: Independent Read-Only `research` subagent (`conversationId`: `3d8c36a3-7342-4dd4-bb15-6b11396474e3`)
- **Review Timestamp (UTC)**: `2026-11-23T12:17:16Z`
- **Verdict**: **`ACCEPT WITH ERRATA`** (non-blocking presentation/labeling errata resolved in [diag_b_report.md](diag_b_report.md))

---

## 1. Audit Scope & Code Isolation

1. **Zero Core SLAM Edits**: Independently verified `git diff --stat -- train_slam.py scene/__init__.py ros_bridge.py replay_bridge.py scene/gaussian_model.py gaussian_renderer/__init__.py utils/forgetting_strata.py` is empty, and `python3 research/tools/code_metrics.py` matches [diag_b_landing.md](../arch/diag_b_landing.md) (`train_slam.py`: 7339 lines / 241 flags / `training()` 3109 lines).
2. **Pure CPU / No Future Leakage**: `output/graduation/diag_b/run_diag_b.py` only reads frozen post-hoc artifacts; `window_latest_ts` is computed strictly as `max(header_ts)` over `in_window_at_end` (`n=32`) frames across all 8 analyzed runs in the camera header stamp clock domain.
3. **Pose Transform Consistency**: Verified D01 `T_cw = T_lc @ inv(T_wi)` matches `pair_live.jsonl` `odom_asset.w2c` to `max |Δ| = 4.441e-15` (82/82 train `image_md5`), and Oxford `replay/*.npz` `pose` is `T_cw` aligned to `manifest_official_cam0_128.json` via train-only `references_360s.json["official_to_online"]`.
4. **Truthful Gap**: `Delta_forget = PSNR_leave - PSNR_final` is explicitly kept `not_measured` (requires Phase 2 eviction-time render hook).

## 2. Independently Recomputed Denominators & Metrics

All key denominators and values were recomputed directly from raw CSV/JSON inputs and matched [diag_b_results.json](../../output/graduation/diag_b/diag_b_results.json) to `< 1e-12`:
- **D01 `a6_qc`**: `82` train KFs (`32 in_window_at_end + 32 retained_in_pool + 7 replaced_from_pool + 11 rejected_on_offer`), `4,461` completed updates vs `4,462` replay log rows (1 uncompleted selection on `uid=207`), `40` `fixed40` + `98` `last_train`.
- **P3 (6 runs, seeds 0/1/2 × `tb1`/`b11`)**: `82` train KFs and `40` `fixed40` frames per run; all stratum means/medians matched.
- **Oxford `OXF-FULL-B1-R4`**: `248` train KFs (`32 in_window_at_end` with mean `8.406` updates, min `1`; `216 evicted` = `32 retained_in_pool` + `72 replaced_from_pool` [max tail gap `5,848` iters] + `112 rejected_on_offer` [strictly `0` post-window replay]), `9,657` completed updates, `128` held-out frames (`23 in` + `105 out`; `out105` OLS `-2.663 dB/100s`, pool-retained vs evicted median gap `+2.777 dB`).

## 3. Non-Blocking Errata Identified & Resolved in Report

1. D01 `fixed40` `by_spatial_pose` (`18.482` vs `16.534 dB`, `n=4 < 5`) vs `by_time` (`18.185` vs `18.311 dB`) comparison: now both are explicitly presented in [diag_b_report.md](diag_b_report.md), and Table 2.2 (`P3`) is explicitly labeled `by_time`.
2. `mid` PSNR range across the 6 `P3` runs (`16.21–16.53 dB`) separated from `a6_qc` (`16.58 dB`).
3. Out-of-window filter clarified as `nearest_*_kf_status != "in_window_at_end"` (since trailing window frames also have `distance_sec > 0`).
4. Table 1.2 column 4 labeled `in_window_sel` (`22.125` for `rejected_on_offer`), `P10` added to Table 2.1, and `retained_in_pool` max (`133`) separated from `replaced_from_pool` max (`462`).

## 4. Final Verdict

`DIAG-B` satisfies all [diag_b_prereg.md](diag_b_prereg.md) criteria and is approved for closure (`closed / measured`, with $\Delta_{\mathrm{forget}}$ remaining `not_measured` until Phase 2).
